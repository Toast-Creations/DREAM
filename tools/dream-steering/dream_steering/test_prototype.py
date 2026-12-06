import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import torch
from transformers import MistralConfig, MistralForCausalLM, Qwen3Config, Qwen3ForCausalLM
from .prototype import (ClosedLoopController, LiveCritic, SteeringState, extract_bank, floor_attention,
                        middle, parse_critique, steering)
from . import prototype
from .prototype import draft_seeds, gain, generation_config
from .run import ARMS, pairs


class FakeChat:
    """Character-level stand-in for a chat tokenizer with offsets (0.1.3 calibration path)."""
    eos_token_id = 31

    def _ids(self, text):
        return [ord(c) % 29 + 1 for c in text]

    def apply_chat_template(self, messages, add_generation_prompt=True, tokenize=True, return_tensors=None, **_):
        text = "".join(f"<{m['role']}>{m['content']}" for m in messages) + "<gen>"
        return torch.tensor([self._ids(text)]) if tokenize else text

    def __call__(self, text, add_special_tokens=False, return_offsets_mapping=False, return_tensors=None):
        out = {"input_ids": torch.tensor([self._ids(text)])}
        if return_offsets_mapping:
            out["offset_mapping"] = torch.tensor([[(i, i + 1) for i in range(len(text))]])
        return out


def tiny(cfg_type=None, model_type=None):
    cfg_type, model_type = cfg_type or Qwen3Config, model_type or Qwen3ForCausalLM
    cfg = cfg_type(vocab_size=32, hidden_size=32, intermediate_size=48, num_hidden_layers=6,
                   num_attention_heads=4, num_key_value_heads=2, head_dim=8, max_position_embeddings=256)
    cfg._attn_implementation = "eager"
    torch.manual_seed(0)
    return model_type(cfg).eval()


REF = dict(novelty=1, practicality=3, coherence=3)     # 0.1.6: the block's reference critique


class PrototypeTests(unittest.TestCase):
    def test_mask(self):
        torch.manual_seed(4)
        q = torch.randn(2, 4, 2, 4)
        k, v = torch.randn(2, 2, 5, 4), torch.randn(2, 2, 5, 4)
        mask = torch.tensor([[[[0., 0., 0., 0., -torch.inf], [-torch.inf, 0., 0., 0., 0.]]],
                             [[[-torch.inf]*5, [-torch.inf, -torch.inf, 0., 0., 0.]]]])
        cfg = SimpleNamespace(dream_heads=[1, 3], dream_epsilon=.04)
        m = SimpleNamespace(training=False, num_key_value_groups=2, config=cfg)
        _, w = floor_attention(m, q, k, v, mask, .5)
        valid = mask == 0
        base = ((q @ k.repeat_interleave(2, dim=1).transpose(-1,-2))*.5 + mask).softmax(-1).nan_to_num()
        torch.testing.assert_close(w[:, [0,2]], base[:, [0,2]])
        torch.testing.assert_close(w[:, [1,3]], .96*base[:, [1,3]]+.04*valid/valid.sum(-1,keepdim=True).clamp_min(1))
        self.assertTrue(torch.isfinite(w).all())

    @torch.inference_mode()
    def test_real_architectures(self):
        tokenize = FakeChat()
        for cfg_type, model_type in [(Qwen3Config, Qwen3ForCausalLM), (MistralConfig, MistralForCausalLM)]:
            m = tiny(cfg_type, model_type)
            cfg = m.config
            ids = torch.tensor([[1, 2, 3, 4]])
            orig = m(ids).logits
            for proj in ("down_proj", "up_proj", "gate_proj"):
                bank = extract_bank(m, tokenize, proj)
                states = [SteeringState(alpha=.2), SteeringState(epsilon=.04), SteeringState(alpha=.2, epsilon=.04)]
                for state in states:
                    with steering(m, state, bank, proj):
                        output = m(ids)
                        self.assertGreater((output.logits-orig).abs().max().item(), 0.)
                        cached = m(ids[:,-1:], past_key_values=m(ids[:,:-1]).past_key_values)
                        torch.testing.assert_close(cached.logits[:,-1], output.logits[:,-1], atol=1e-5, rtol=1e-4)
                with self.assertRaises(RuntimeError), steering(m, states[-1], bank, proj):
                    raise RuntimeError("forced cleanup")
                self.assertTrue(torch.equal(orig, m(ids).logits))
                for i in middle(m):
                    self.assertFalse(getattr(m.model.layers[i].mlp, proj)._forward_hooks)
                    self.assertIs(m.model.layers[i].self_attn.config, cfg)

    def test_controller_and_export(self):
        traces = {}
        for arm in ARMS:
            critic = Mock()
            critic.score.side_effect = [dict(novelty=1, practicality=p, coherence=3)
                                        for p in (3, 1, 3)]
            traces[arm] = ClosedLoopController(critic).run("task", arm, lambda p,s,i:p, [11, 12, 13],
                                                           reference=REF)
            first, second, third = traces[arm]
            self.assertEqual(second["state"]["alpha"] > 0, arm in ("DREAM-Full","DREAM-MLP","DREAM-Ramp"))
            self.assertEqual(second["state"]["epsilon"] > 0, arm in ("DREAM-Full","DREAM-Floor","DREAM-Ramp"))
            # 0.1.3: low practicality slows the ramp and turns the reminder on; it no longer clears the floor.
            self.assertEqual(third["state"]["epsilon"] > 0, arm in ("DREAM-Full","DREAM-Floor","DREAM-Ramp"))
            # 0.1.4: the ramp arm ignores the critic, so no critic-triggered reminder.
            self.assertEqual(third["state"]["reanchor"], arm != "DREAM-Ramp")
            if arm == "DREAM-Full":
                # 0.1.7: unchanged novelty -> plain step; then quality fell 2 -> hold.
                self.assertEqual([r["state"]["alpha"] for r in traces[arm]], [.1, .2, .2])
                self.assertEqual([r["state"]["epsilon"] for r in traces[arm]], [.05, .15, .15])
            if arm == "Baseline":       # 0.1.7: no gains, no control row
                self.assertFalse(any("control" in r for r in traces[arm]))
        self.assertEqual(len(list(pairs("task","block",traces))), 10)

    def test_replay_ignores_live_scores(self):
        critic = Mock()
        critic.score.return_value = dict(novelty=0, practicality=0, coherence=0)
        schedule = [SteeringState(alpha=.1, epsilon=.01), SteeringState("repurposing", .3, .02)]
        trace = ClosedLoopController(critic, 2).run("task", "DREAM-Replay", lambda p,s,i:p, [7, 8], schedule)
        self.assertEqual(critic.score.call_count, 2)
        self.assertEqual(trace[1]["state"]["concept_id"], "repurposing")
        self.assertEqual(trace[1]["draft"], "task")
        self.assertEqual(trace[1]["state"]["alpha"], .3)


class RevisionTests(unittest.TestCase):
    """0.1.1 behaviour: critic reprompt, persistent reminder, position-0 exclusion."""
    GOOD = '{"novelty": 2, "practicality": 3, "coherence": 3}'

    def test_parse_accepts_fence_only(self):
        self.assertEqual(parse_critique("```json\n" + self.GOOD + "\n```")["novelty"], 2)
        for bad in ("Here: " + self.GOOD, self.GOOD[:-1] + ', "extra": 1}',
                    self.GOOD[:-1] + ', "next_concept_id": "inversion"}',     # 0.1.6: field removed
                    self.GOOD.replace("2", "5"), self.GOOD.replace("2", "2.5")):
            with self.assertRaises(ValueError):
                parse_critique(bad)

    def test_reprompt_then_success_and_final_stop(self):
        seen = []
        def fake(model, tok, messages, tokens, temperature=0.):
            seen.append(messages)
            return replies.pop(0)
        orig = prototype.complete
        prototype.complete = fake
        try:
            replies = ["Sure! Here is my rating.", self.GOOD]
            critic = LiveCritic(None, None)
            self.assertEqual(critic.score("task", "draft")["coherence"], 3)
            self.assertEqual([a["error"] is None for a in critic.last_attempts], [False, True])
            self.assertEqual([m["role"] for m in seen[1]], ["user", "assistant", "user"])
            self.assertEqual(seen[1][1]["content"], "Sure! Here is my rating.")
            replies = ["no"] * 3
            with self.assertRaises(ValueError):
                critic.score("task", "draft")
            self.assertEqual(len(critic.last_attempts), 3)
        finally:
            prototype.complete = orig

    def test_reminder_persists_after_failure(self):
        critic = Mock()
        critic.score.side_effect = [dict(novelty=1, practicality=1, coherence=3),
                                    dict(novelty=0, practicality=3, coherence=3),    # 0.1.7: a drop rotates
                                    dict(novelty=1, practicality=3, coherence=3)]
        prompts = []
        trace = ClosedLoopController(critic).run("task", "DREAM-Full", lambda p,s,i: prompts.append(p) or p, [3, 4, 5],
                                                 reference=REF)
        self.assertEqual([t["state"]["reanchor"] for t in trace], [False, True, True])
        self.assertEqual(trace[2]["state"]["concept_id"], "biomimicry")
        self.assertGreater(trace[2]["state"]["alpha"], 0)
        self.assertTrue(prompts[2].endswith("before giving the final answer."))

    @torch.inference_mode()
    def test_bank_ignores_template_and_position_zero(self):
        m = tiny()
        tok = FakeChat()
        # Inflate every non-content position (chat template tokens and position 0) of the last
        # middle layer's down_proj output. Content positions of that same output are computed
        # before the change, so the recorded bank entry must not move.
        last = list(middle(m))[-1]
        plain = extract_bank(m, tok, "down_proj")
        def inflate(_m, _a, out):
            ids = out.shape[1]
            keep = torch.zeros(ids, dtype=torch.bool)
            for text in [*prototype.NEUTRAL, *[t for ts in prototype.CONCEPTS.values() for t in ts]]:
                k = prototype.content_inputs(tok, text)[1][0]
                if len(k) == ids and torch.equal(prototype.content_inputs(tok, text)[0][0],
                                                 torch.tensor(tok._ids(tok.apply_chat_template(
                                                     [{"role": "user", "content": text}], tokenize=False)))):
                    keep = k
            out = out.clone(); out[:, ~keep] *= 1e4
            return out
        handle = m.model.layers[last].mlp.down_proj.register_forward_hook(inflate)
        try:
            spiked = extract_bank(m, tok, "down_proj")
        finally:
            handle.remove()
        for concept in prototype.CONCEPTS:
            torch.testing.assert_close(plain[concept, last], spiked[concept, last])


class ReviewFixTests(unittest.TestCase):
    """0.1.2 review fixes."""

    def test_generation_config_ignores_checkpoint_defaults(self):
        from transformers import GenerationConfig
        cfg = Qwen3Config(vocab_size=32, hidden_size=32, intermediate_size=48, num_hidden_layers=2,
                          num_attention_heads=4, num_key_value_heads=2, head_dim=8, max_position_embeddings=96)
        m = Qwen3ForCausalLM(cfg).eval()
        # What Qwen2.5-1.5B-Instruct ships, with a version new enough to trigger default merging.
        m.generation_config = GenerationConfig(do_sample=True, temperature=.7, top_p=.8, top_k=20,
                                               repetition_penalty=1.1, eos_token_id=[5, 6],
                                               transformers_version="4.57.6")
        tok = SimpleNamespace(eos_token_id=5)
        greedy = generation_config(m, tok, 8)
        final, _ = m._prepare_generation_config(greedy, use_model_defaults=False)
        self.assertEqual((final.do_sample, final.repetition_penalty, final.eos_token_id), (False, 1.0, [5, 6]))
        sampled, _ = m._prepare_generation_config(generation_config(m, tok, 8, 1.3), use_model_defaults=False)
        self.assertEqual((sampled.temperature, sampled.top_p, sampled.top_k, sampled.repetition_penalty),
                         (1.3, .95, 0, 1.0))

    @torch.inference_mode()
    def test_complete_reports_truncation(self):
        cfg = Qwen3Config(vocab_size=32, hidden_size=32, intermediate_size=48, num_hidden_layers=2,
                          num_attention_heads=4, num_key_value_heads=2, head_dim=8, max_position_embeddings=96)
        m = Qwen3ForCausalLM(cfg).eval()
        m.generation_config.eos_token_id = 31
        tok = SimpleNamespace(eos_token_id=31, apply_chat_template=lambda *a, **k: torch.tensor([[1, 2, 3]]),
                              decode=lambda ids, **k: " ".join(map(str, ids.tolist())))
        torch.manual_seed(0)
        text, info = prototype.complete(m, tok, "x", 5, 1.3, info=True)
        self.assertEqual(info["prompt_tokens"], 3)
        self.assertLessEqual(info["new_tokens"], 5)
        self.assertEqual(info["hit_token_cap"], "31" not in text.split())

    def test_draft_seeds(self):
        a = draft_seeds(11, 0, 3)
        self.assertEqual(a, draft_seeds(11, 0, 3))                  # same for every arm of a block
        others = draft_seeds(12, 0, 3) + draft_seeds(11, 1, 3)
        self.assertFalse(set(a) & set(others))                      # 0.1.1 reused s+1 seeds
        self.assertEqual(len(set(a)), 3)

    def test_gain_rounding_and_metadata(self):
        critic = Mock()
        critic.score.return_value = dict(novelty=0, practicality=3, coherence=3)
        critic.last_attempts = [{"raw": "{}", "error": None}]
        trace = ClosedLoopController(critic).run("t", "DREAM-Full", lambda p, s, i: (p, {"new_tokens": 4}), [1, 2, 3],
                                                reference=dict(novelty=2, practicality=3, coherence=3))
        # novelty fell by 2 -> step x2 (0.3, the cap); then unchanged -> plain step, capped
        self.assertEqual([r["state"]["alpha"] for r in trace], [.1, .3, .3])
        self.assertEqual(trace[0]["generation"], {"new_tokens": 4})
        self.assertIn("critic_seconds", trace[0])

    def test_partial_trace_on_stop(self):
        critic = Mock()
        critic.score.side_effect = [dict(novelty=4, practicality=3, coherence=3),
                                    prototype.CritiqueError("Malformed live critique")]
        critic.last_attempts = [{"raw": "no", "error": "bad"}]
        with self.assertRaises(ValueError) as caught:
            ClosedLoopController(critic).run("t", "Baseline", lambda p, s, i: p, [1, 2, 3])
        partial = caught.exception.partial_trace
        self.assertEqual(len(partial), 2)
        self.assertNotIn("critique", partial[1])
        self.assertEqual(partial[1]["critic_attempts"], [{"raw": "no", "error": "bad"}])

    def test_compact_and_resume_bookkeeping(self):
        import json, tempfile
        from pathlib import Path
        from .run import compact
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            (out / "blocks.jsonl").write_text(json.dumps({"block": "task0000.s11"}) + "\n")
            (out / "drafts.jsonl").write_text("".join(json.dumps({"block": b, "arm": "Baseline"}) + "\n"
                                                      for b in ("task0000.s11", "task0001.s11")))
            (out / "pairs.jsonl").write_text("".join(json.dumps({"pair_id": f"{b}.Baseline-vs-DREAM-MLP"}) + "\n"
                                                     for b in ("task0000.s11", "task0001.s11")))
            self.assertEqual(compact(out), {"task0000.s11"})
            self.assertEqual(len((out / "drafts.jsonl").read_text().splitlines()), 1)
            self.assertEqual(len((out / "pairs.jsonl").read_text().splitlines()), 1)

    def test_evaluate_expected_pairs_multi_seed(self):
        from .evaluate import expected_pairs
        manifest = {"args": {"seeds": "[11, 12]"}, "arms": list(ARMS)}
        self.assertEqual(len(expected_pairs(manifest, ["a", "b"])), 2 * 2 * 10)
        from .run import contrast_list
        core = contrast_list(ARMS)
        self.assertEqual(len(expected_pairs({**manifest, "contrasts": core}, ["a"])), 2 * 6)
        self.assertEqual(len(expected_pairs({"args": {"seed": "11"}}, ["a"])), 6)

    def test_analysis(self):
        import json, tempfile
        from pathlib import Path
        from .analyze import analyze
        def rec(pid, fwd, rev, a, b):
            def order(A, B, v):
                canon = {"A": A, "B": B, "TIE": "TIE"}[v]
                return {"A": A, "B": B, "raw": {d: v for d in DIMS4}, "canonical": {d: canon for d in DIMS4}}
            return {"pair_id": pid, "complete": True, "orders": {"forward": order(a, b, fwd), "reverse": order(b, a, rev)}}
        DIMS4 = ("useful_originality", "novelty", "usefulness", "coherence")
        with tempfile.TemporaryDirectory() as d:
            run = Path(d)
            (run / "manifest.jsonl").write_text(json.dumps({"arms": list(ARMS), "args": {"seeds": "[11]"}}) + "\n")
            pids = [f"task000{i}.s11.Baseline-vs-DREAM-Full" for i in range(3)]
            (run / "pairs.jsonl").write_text("".join(json.dumps({"pair_id": p}) + "\n" for p in pids))
            (run / "evaluation").mkdir()
            js = [rec(pids[0], "B", "A", "Baseline", "DREAM-Full"),   # Full wins in both orders
                  rec(pids[1], "A", "A", "Baseline", "DREAM-Full"),   # hard flip
                  rec(pids[2], "TIE", "A", "Baseline", "DREAM-Full")] # split
            (run / "evaluation/judgments.jsonl").write_text("".join(json.dumps(j) + "\n" for j in js))
            s = analyze(run)
            row = next(r for r in s["contrasts"] if r["contrast"] == "DREAM-Full vs Baseline"
                       and r["dimension"] == "useful_originality")
            self.assertEqual((row["win"], row["tie"], row["loss"], row["split"], row["flip"]), (1, 1, 0, 1, 1))
            self.assertEqual((row["tasks_favouring"], row["tasks_against"], row["tasks_even"]), (1, 0, 2))
            self.assertEqual(s["hard_flips"]["useful_originality"], 1)
            self.assertTrue((run / "evaluation/analysis.md").is_file())


class InfluenceTests(unittest.TestCase):
    """0.1.3: critic influence, final-draft tolerance, multi-phrasing frozen bank."""
    OK = dict(novelty=3, practicality=3, coherence=3)

    def run_arm(self, scores, weight=prototype.CRITIC_WEIGHT, arm="DREAM-Full", drafts=None, reference=None):
        critic = Mock()
        critic.score.side_effect = scores
        texts = iter(drafts or ["fine answer"] * 3)
        return ClosedLoopController(critic, 3, weight).run("t", arm, lambda p, s, i: next(texts), [1, 2, 3],
                                                           reference=reference or self.OK)

    def test_signal(self):
        sig = prototype.critic_signal
        d = lambda n, p=3, c=3: dict(novelty=n, practicality=p, coherence=c)
        self.assertEqual(sig(d(3), d(3)), 0)           # 0.1.7: unchanged novelty is neutral
        self.assertEqual(sig(d(2), d(3)), .5)          # novelty fell by 1: push harder
        self.assertEqual(sig(d(1), d(3)), 1)           # fell by 2: push hardest
        self.assertEqual(sig(d(4), d(3)), 0)           # novelty rose: plain step
        self.assertEqual(sig(d(4, 2), d(3)), -1)       # novelty rose but quality fell by 1
        self.assertEqual(sig(d(4, 4), d(3)), 0)        # quality rise is not rewarded
        self.assertEqual(sig(d(3, 1, 1), d(3, 1, 1)), -1)    # absolute quality below 2 still restrains
        self.assertEqual(sig(d(0, 0, 0), d(4, 4, 4)), -1)

    def test_weight_zero_is_plain_ramp(self):
        bad = dict(novelty=4, practicality=3, coherence=3)
        good = dict(novelty=0, practicality=4, coherence=4)
        for scores in ([bad] * 3, [good] * 3):
            trace = self.run_arm(scores, weight=0.)
            self.assertEqual([r["state"]["alpha"] for r in trace], [.1, .2, .3])
            self.assertEqual([r["state"]["epsilon"] for r in trace], [.05, .15, .25])

    def test_critic_can_hold_but_not_reverse(self):
        worst = dict(novelty=4, practicality=0, coherence=0)
        trace = self.run_arm([worst] * 3)
        self.assertEqual([r["state"]["alpha"] for r in trace], [.1, .1, .1])
        self.assertEqual([r["state"]["reanchor"] for r in trace], [False, True, True])
        self.assertEqual(trace[0]["control"], {"signal": -1, "step_scale": 0, "critic_used": True,
                                               "novelty_change": 1, "quality_change": -3})

    def test_degenerate_output_forces_backoff(self):
        trace = self.run_arm([self.OK] * 3, drafts=["", "fine answer", "fine answer"])
        self.assertEqual(trace[1]["state"], {"concept_id": "inversion", "alpha": 0.0, "epsilon": 0.0, "reanchor": True})

    def test_final_critique_failure_is_recorded(self):
        trace = self.run_arm([self.OK, self.OK, prototype.CritiqueError("bad")])
        self.assertIsNone(trace[2]["critique"])
        self.assertIn("critic_failed", trace[2])
        self.assertFalse(trace[2]["flags"]["possible_constraint_drift"])

    def test_earlier_critique_failure_still_stops(self):
        with self.assertRaises(prototype.CritiqueError):
            self.run_arm([self.OK, prototype.CritiqueError("bad"), self.OK])

    def test_other_errors_on_final_draft_still_stop(self):
        with self.assertRaises(RuntimeError):
            self.run_arm([self.OK, self.OK, RuntimeError("cuda")])

    def test_calibration_set(self):
        self.assertTrue(all(len(v) == 6 for v in prototype.CONCEPTS.values()))
        self.assertEqual(len(prototype.NEUTRAL), 6)
        texts = [*prototype.NEUTRAL, *[t for v in prototype.CONCEPTS.values() for t in v]]
        self.assertEqual(len(set(texts)), len(texts))

    def test_content_inputs_marks_only_text(self):
        ids, keep = prototype.content_inputs(FakeChat(), "abc def")
        self.assertEqual(keep.sum().item(), 7)
        self.assertFalse(keep[0, :6].any())     # "<user>"
        self.assertFalse(keep[0, -5:].any())    # "<gen>"

    @torch.inference_mode()
    def test_bank_freeze_roundtrip_and_diagnostics(self):
        import tempfile
        from pathlib import Path
        m = tiny()
        diag = {}
        bank = extract_bank(m, FakeChat(), "down_proj", diag)
        self.assertEqual(len(diag["phrasing_consistency"]), 3 * len(middle(m)))
        self.assertEqual(len(diag["concept_cosine"]), 3 * len(middle(m)))
        meta = dict(generator="g", projection="down_proj", calibration_sha256=prototype.calibration_sha256(),
                    layers=list(middle(m)))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "bank.pt"
            prototype.save_bank(bank, path, meta)
            loaded = prototype.load_bank(path, meta, "cpu")
            self.assertEqual(set(loaded), set(bank))
            for k in bank:
                self.assertTrue(torch.equal(loaded[k], bank[k]))
            with self.assertRaises(ValueError):
                prototype.load_bank(path, {**meta, "projection": "up_proj"}, "cpu")


class PushRampReplayTests(unittest.TestCase):
    """0.1.4: push-matched projections, the ramp arm, contrasts, yoked replay."""

    def test_ramp_ignores_critic(self):
        critic = Mock()
        critic.score.side_effect = [dict(novelty=0, practicality=0, coherence=4)] * 3
        trace = ClosedLoopController(critic).run("t", "DREAM-Ramp", lambda p, s, i: "fine answer", [1, 2, 3],
                                                 reference=REF)
        self.assertEqual([r["state"]["alpha"] for r in trace], [.1, .2, .3])
        self.assertEqual([r["state"]["epsilon"] for r in trace], [.05, .15, .25])
        self.assertEqual({r["state"]["concept_id"] for r in trace}, {"inversion"})
        self.assertFalse(any(r["state"]["reanchor"] for r in trace))
        self.assertEqual(critic.score.call_count, 3)
        self.assertFalse(trace[0]["control"]["critic_used"])

    def test_core_contrasts(self):
        from .run import contrast_list
        core = contrast_list(ARMS)
        self.assertEqual(len(core), 6)
        self.assertIn(("DREAM-Full", "DREAM-Ramp"), core)
        self.assertIn(("DREAM-MLP", "Baseline"), core)
        self.assertEqual(len(contrast_list((*ARMS, "DREAM-Replay"))), 7)
        self.assertEqual(len(contrast_list(ARMS, "all")), 10)

    @torch.inference_mode()
    def test_push_matching(self):
        for proj in ("gate_proj", "up_proj", "down_proj"):
            m = tiny()
            diag = {}
            extract_bank(m, FakeChat(), proj, diag)
            ratios = {k: v for k, v in diag["push_ratio"].items() if k.endswith(f"@{prototype.PUSH_REF_ALPHA}")}
            self.assertEqual(len(ratios), 3 * len(middle(m)))
            for k, v in ratios.items():
                self.assertAlmostEqual(v, 1.0, delta=.02, msg=f"{proj} {k}")
            if proj == "down_proj":     # exactly linear: matched at every alpha
                for v in diag["push_ratio"].values():
                    self.assertAlmostEqual(v, 1.0, delta=1e-3)
            self.assertEqual(diag["scaling"], prototype.bank_scaling(proj))

    def make_dev_run(self, d, blocks):
        import json
        from pathlib import Path
        run = Path(d) / "dev"
        run.mkdir()
        tasks = json.dumps(["dev task"]).encode()
        (run / "tasks.json").write_bytes(tasks)
        (run / "bank.pt").write_bytes(b"bank")
        args = {k: "x" for k in ("generator", "critic", "projection", "head_fraction", "temperature", "tokens",
                                 "critic_weight")}
        args["iterations"] = "2"
        from .replay import controller_constants
        (run / "manifest.jsonl").write_text(json.dumps({"args": args, "task_sha256": __import__("hashlib").sha256(tasks).hexdigest()}) + "\n"
                                            + json.dumps({"controller": dict(controller_constants(), critic_weight=.5)}) + "\n")
        (run / "blocks.jsonl").write_text("".join(json.dumps({"block": b}) + "\n" for b in blocks))
        rows = [{"block": b, "arm": "DREAM-Full", "trace": [{"state": {"concept_id": "inversion", "alpha": .1, "epsilon": 0., "reanchor": False}},
                                                            {"state": {"concept_id": "inversion", "alpha": .1 + .1 * n, "epsilon": 0., "reanchor": False}}]}
                for n, b in enumerate(blocks)]
        (run / "drafts.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        return run, args

    def test_yoked_replay(self):
        import json, tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from .replay import load_schedule, main, pick
        with tempfile.TemporaryDirectory() as d:
            run, args = self.make_dev_run(d, ["task0000.s1", "task0000.s2", "task0000.s3"])
            with self.assertRaises(ValueError):          # fewer than 4 schedules
                main([str(run), str(Path(d) / "r0.json")])
            out = Path(d) / "r.json"
            main([str(run), str(out), "--min-schedules", "2"])
            record = json.loads(out.read_text())
            self.assertEqual([s["block"] for s in record["schedules"]], ["task0000.s1", "task0000.s2", "task0000.s3"])
            self.assertEqual(record["changing_schedules"], 2)
            ns = SimpleNamespace(**{**args, "iterations": 2}, bank=run / "bank.pt")
            schedules, sha = load_schedule(out, ["held-out task"], ns)
            self.assertEqual(len(schedules), 3)
            with self.assertRaises(ValueError):          # overlap with development tasks
                load_schedule(out, ["Dev  TASK"], ns)
            other = Path(d) / "other.pt"; other.write_bytes(b"other")
            with self.assertRaises(ValueError):          # different bank
                load_schedule(out, ["held-out task"], SimpleNamespace(**{**vars(ns), "bank": other}))
        picks = [pick(s, t, 3) for s in range(5) for t in range(20)]
        self.assertEqual(picks, [pick(s, t, 3) for s in range(5) for t in range(20)])
        self.assertEqual(set(picks), {0, 1, 2})


class SmokeFixTests(unittest.TestCase):
    """0.1.5: fixes from the first GPU smoke run."""

    def test_degenerate_catches_single_char_runs(self):
        self.assertTrue(prototype.degenerate("!" * 96))
        self.assertTrue(prototype.degenerate("! ! ! ! ! ! ! ! ! ! ! ! ! ! ! ! ! ! ! ! ! ! ok"))
        self.assertFalse(prototype.degenerate("Use the inner tube as a flexible grow light diffuser over the bench."))
        self.assertFalse(prototype.degenerate("Wait!!!"))

    def test_preflight_example_is_not_a_task(self):
        import json
        tasks = json.loads((Path(__file__).parent / "smoke.json").read_text())
        self.assertNotIn(prototype.PREFLIGHT["task"], tasks)


class ScreenFixTests(unittest.TestCase):
    """0.1.6: generator as critic, relative critic signal, new gain ranges, concept-hit check."""
    OK = dict(novelty=3, practicality=3, coherence=3)

    def test_gain_ranges(self):
        self.assertEqual(prototype.CAPS, {"alpha": .3, "epsilon": .3})
        SteeringState(epsilon=.3)
        SteeringState(epsilon=prototype.EPSILON_LIMIT)
        with self.assertRaises(ValueError):
            SteeringState(epsilon=prototype.EPSILON_LIMIT + .01)

    def test_steered_arms_need_reference(self):
        critic = Mock()
        critic.score.return_value = self.OK
        for arm in ("DREAM-MLP", "DREAM-Floor", "DREAM-Full", "DREAM-Ramp"):
            with self.assertRaises(ValueError):
                ClosedLoopController(critic).run("t", arm, lambda p, s, i: "x", [1, 2, 3])
        ClosedLoopController(critic).run("t", "Baseline", lambda p, s, i: "x", [1, 2, 3])

    def test_reference_is_unsteered_and_uses_draft_one_seed(self):
        critic = Mock()
        critic.score.return_value = self.OK
        critic.last_attempts = [{"raw": "{}", "error": None}]
        seen = []
        ref = ClosedLoopController(critic).reference("t", lambda p, s, i: seen.append((s, i)) or ("draft", {"n": 1}), 42)
        self.assertEqual(seen, [(SteeringState(), 42)])
        self.assertEqual(ref["critique"], self.OK)
        self.assertEqual(ref["draft"], "draft")

    def test_concept_rotates_only_on_novelty_drop(self):
        flat = [dict(novelty=3, practicality=3, coherence=3)] * 3
        trace = InfluenceTests.run_arm(InfluenceTests(), flat)
        # 0.1.7: unchanged novelty -> no rotation and the plain ramp (0.1.6 rotated and sped up)
        self.assertEqual({r["state"]["concept_id"] for r in trace}, {"inversion"})
        self.assertEqual([r["state"]["alpha"] for r in trace], [.1, .2, .3])
        self.assertEqual([r["control"]["step_scale"] for r in trace[:2]], [1, 1])
        falling = [dict(novelty=n, practicality=3, coherence=3) for n in (2, 1, 1)]
        trace = InfluenceTests.run_arm(InfluenceTests(), falling)
        self.assertEqual([r["state"]["concept_id"] for r in trace], ["inversion", "biomimicry", "repurposing"])
        rising = [dict(novelty=n, practicality=3, coherence=3) for n in (4, 4, 4)]
        trace = InfluenceTests.run_arm(InfluenceTests(), rising)
        self.assertEqual({r["state"]["concept_id"] for r in trace}, {"inversion"})
        self.assertEqual(prototype.next_concept("repurposing"), "inversion")
        # the ramp arm never rotates
        trace = InfluenceTests.run_arm(InfluenceTests(), falling, arm="DREAM-Ramp")
        self.assertEqual({r["state"]["concept_id"] for r in trace}, {"inversion"})

    @torch.inference_mode()
    def test_critic_refuses_while_its_model_is_steered(self):
        m = tiny()
        bank = extract_bank(m, FakeChat(), "down_proj")
        critic = LiveCritic(m, FakeChat())
        with steering(m, SteeringState(alpha=.2), bank):
            with self.assertRaises(RuntimeError):
                critic.score("t", "d")
            with self.assertRaises(ValueError), steering(m, SteeringState(alpha=.2), bank):
                pass
        self.assertFalse(m._dream_steering_active)

    def test_replay_refuses_other_controller_constants(self):
        import json, tempfile
        from .replay import load_schedule, main
        with tempfile.TemporaryDirectory() as d:
            run, args = PushRampReplayTests.make_dev_run(PushRampReplayTests(), d, ["a.s1", "a.s2"])
            out = Path(d) / "r.json"
            main([str(run), str(out), "--min-schedules", "2"])
            ns = SimpleNamespace(**{**args, "iterations": 2}, bank=run / "bank.pt")
            load_schedule(out, ["held-out"], ns)
            record = json.loads(out.read_text())
            record["controller"]["caps"]["epsilon"] = .04
            out.write_text(json.dumps(record))
            with self.assertRaises(ValueError):
                load_schedule(out, ["held-out"], ns)
            lines = (run / "manifest.jsonl").read_text().splitlines()
            (run / "manifest.jsonl").write_text(lines[0] + "\n")         # a pre-0.1.6 development run
            with self.assertRaises(ValueError):
                main([str(run), str(Path(d) / "r2.json"), "--min-schedules", "2"])


class ConceptCheckTests(unittest.TestCase):
    """0.1.8: three yes/no questions per draft instead of one four-way choice."""

    def test_parse_and_questions(self):
        from . import concepts
        self.assertTrue(concepts.parse_answer('```json\n{"evidence": "runs backwards", "answer": "yes"}\n```'))
        self.assertFalse(concepts.parse_answer('{"evidence": "nothing", "answer": "no"}'))
        for bad in ('{"evidence": "x", "answer": "maybe"}', 'yes', '{"answer": "yes"}',
                    '{"evidence": "x", "answer": "yes", "why": 1}', '{"evidence": 3, "answer": "no"}'):
            with self.assertRaises(ValueError):
                concepts.parse_answer(bad)
        self.assertEqual(set(concepts.QUESTIONS), set(prototype.CONCEPTS))
        flat = {p for v in prototype.CONCEPTS.values() for p in v}
        self.assertFalse(flat & set(concepts.QUESTIONS.values()))
        self.assertIn(concepts.QUESTIONS["biomimicry"], concepts.prompt("t", "a", "biomimicry"))

    def test_classifier_reprompts_and_records_failure(self):
        from . import concepts
        replies = []
        orig = prototype.complete
        prototype.complete = lambda m, t, messages, tokens, temperature=0.: replies.pop(0)
        try:
            replies[:] = ["maybe", '{"evidence": "a", "answer": "yes"}', '{"evidence": "nothing", "answer": "no"}', "x", "x", "x"]
            labels, attempts = concepts.Classifier(None, None).classify("t", "a")
            self.assertEqual(labels, {"inversion": True, "biomimicry": False, "repurposing": None})
            self.assertEqual([len(attempts[c]) for c in concepts.QUESTIONS], [2, 1, 3])
        finally:
            prototype.complete = orig

    def test_items_and_paired_summary(self):
        import json, tempfile
        from . import concepts
        with tempfile.TemporaryDirectory() as d:
            run = Path(d)
            st = lambda c, a: {"state": {"concept_id": c, "alpha": a, "epsilon": 0., "reanchor": False}, "draft": f"{c}{a}"}
            blocks = [f"task0000.s{s}" for s in range(4)]
            drafts = []
            for b in blocks:
                drafts += [dict(block=b, task="T", arm="Baseline", trace=[st("inversion", 0.)]),
                           dict(block=b, task="T", arm="DREAM-MLP", trace=[st("inversion", .1), st("biomimicry", .2)]),
                           dict(block=b, task="T", arm="DREAM-Floor", trace=[st("inversion", 0.)])]
            drafts.append(dict(block="task0001.s0", task="U", arm="Baseline", trace=[st("inversion", 0.)]))  # uncommitted
            (run / "drafts.jsonl").write_text("".join(json.dumps(r) + "\n" for r in drafts))
            (run / "blocks.jsonl").write_text("".join(json.dumps({"block": b, "reference": {"draft": "ref"}}) + "\n" for b in blocks))
            got = concepts.items(run)
            self.assertEqual(len(got), 16)
            self.assertEqual({g[5] for g in got if g[2] == "DREAM-MLP"}, {"biomimicry"})
            self.assertEqual({g[5] for g in got if g[2] != "DREAM-MLP"}, {None})
            # biomimicry yes: MLP in blocks 0-2, Baseline in blocks 2-3
            bio = {("DREAM-MLP", 0), ("DREAM-MLP", 1), ("DREAM-MLP", 2), ("Baseline", 2), ("Baseline", 3)}
            (run / "concepts").mkdir()
            rows = [dict(key=k, block=b, arm=a, steered_concept=c,
                         labels={"inversion": False, "biomimicry": (a, int(b[-1])) in bio,
                                 "repurposing": None if a == "Reference" else True})
                    for k, b, a, _, _, c in got]
            (run / "concepts/labels.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
            s = concepts.summarize(run)
            h = s["hits"]["DREAM-MLP"]
            self.assertEqual((h["paired"], h["arm_hits"], h["baseline_hits"], h["only_arm"], h["only_baseline"]),
                             (4, 3, 2, 2, 1))
            self.assertEqual(s["unanswered"], 4)
            self.assertEqual(s["yes"]["DREAM-MLP"]["biomimicry"], 3)
            self.assertNotIn("Baseline", s["hits"])
            self.assertTrue((run / "concepts/summary.md").is_file())
            self.assertTrue(s["template_validated"])
            self.assertIn("FAILED held-out validation", (run / "concepts/summary.md").read_text())


class AnswerContrastTests(unittest.TestCase):
    """0.1.9: answer-contrast vectors and the functional biomimicry question."""

    ITEMS = [dict(task="fix a door", positive="copy a burr hook grip", negative="use a wedge under it"),
             dict(task="cool a room", positive="copy a termite mound chimney", negative="open the window wide")]

    def test_answer_inputs_mark_only_the_answer(self):
        tok = FakeChat()
        ids, keep = prototype.answer_inputs(tok, "task", "an answer")
        prefix = tok.apply_chat_template([{"role": "user", "content": "task"}])
        self.assertEqual(ids.shape[-1], prefix.shape[-1] + len("an answer"))
        self.assertFalse(keep[0, :prefix.shape[-1]].any())
        self.assertTrue(keep[0, prefix.shape[-1]:].all())

    def test_bank_ignores_prompt_tokens_and_scales_to_negative_norm(self):
        m, tok = tiny(), FakeChat()
        diag = {}
        plain = prototype.extract_answer_bank(m, tok, "biomimicry", self.ITEMS, diag)
        self.assertEqual(set(plain), {("biomimicry", i) for i in middle(m)})
        last = list(middle(m))[-1]

        def inflate(_m, _a, out):
            n = tok.apply_chat_template([{"role": "user", "content": "x"}]).shape[-1] - 1   # "<user>" + "<gen>" length
            out = out.clone()
            out[:, :n] *= 1e4      # only prompt positions (every task here is longer than 1 char)
            return out
        h = m.model.layers[last].mlp.down_proj.register_forward_hook(inflate)
        try:
            spiked = prototype.extract_answer_bank(m, tok, "biomimicry", self.ITEMS)
        finally:
            h.remove()
        torch.testing.assert_close(plain["biomimicry", last], spiked["biomimicry", last])
        self.assertIn(str(last), diag["item_consistency"])
        with self.assertRaises(ValueError):
            prototype.extract_answer_bank(m, tok, "biomimicry", [dict(task="t", positive="same", negative="same")] * 2)
        with self.assertRaises(ValueError):
            prototype.extract_answer_bank(m, tok, "biomimicry", self.ITEMS[:1])
        self.assertNotEqual(prototype.answer_contrast_sha256(self.ITEMS), prototype.answer_contrast_sha256(self.ITEMS[::-1]))

    def test_functional_question_is_separate_and_validated_template_unchanged(self):
        from . import concepts
        self.assertTrue(concepts.template_sha256().startswith(concepts.VALIDATED_TEMPLATE))
        self.assertIn(concepts.FUNCTIONAL["extract"], concepts.functional_prompt("t", "a"))
        for bad in ('{"organism": "x", "claim": "y"}', '{"organism": "x", "claim": "y", "role": "maybe"}'):
            with self.assertRaises(ValueError):
                concepts.parse_extract(bad)
        seen, replies = [], []
        orig = prototype.complete
        prototype.complete = lambda m, t, messages, tokens, temperature=0.: (seen.append((messages, tokens)) or replies.pop(0))
        try:
            clf = concepts.Classifier(None, None)
            # depends + true -> yes; the check prompt never contains the answer
            replies[:] = ['{"evidence": "gecko", "answer": "yes"}', '{"organism": "gecko", "claim": "toe pads stick by suction", "role": "depends"}',
                          '{"evidence": "setae, van der Waals", "answer": "no"}']
            value, rec = clf.ask_functional("t", "SECRET ANSWER")
            self.assertIs(value, False)
            self.assertNotIn("SECRET ANSWER", seen[-1][0][0]["content"])
            self.assertIn("gecko: toe pads stick by suction", seen[-1][0][0]["content"])
            replies[:] = ['{"evidence": "named organism", "answer": "yes"}', '{"organism": "burdock", "claim": "hooked spines snag fur", "role": "depends"}',
                          '{"evidence": "yes", "answer": "yes"}']
            self.assertIs(clf.ask_functional("t", "a")[0], True)
            # decorative or none -> no, with no second call
            n = len(seen)
            replies[:] = ['{"evidence": "named organism", "answer": "yes"}', '{"organism": "swan", "claim": "curved neck", "role": "decorative"}']
            value, rec = clf.ask_functional("t", "a")
            self.assertIs(value, False); self.assertIsNone(rec["check"]); self.assertEqual(len(seen), n + 2)
            replies[:] = ['{"evidence": "nothing", "answer": "no"}']       # step 0 no -> no further calls
            value, rec = clf.ask_functional("t", "a")
            self.assertIs(value, False); self.assertIsNone(rec["extract"])
            replies[:] = ['{"evidence": "named organism", "answer": "yes"}', "bad", "bad", "bad"]
            self.assertIsNone(clf.ask_functional("t", "a")[0])
        finally:
            prototype.complete = orig
        self.assertEqual(seen[1][1], concepts.FUNCTIONAL_TOKENS)
