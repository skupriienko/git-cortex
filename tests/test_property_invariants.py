"""Hypothesis property tests for FSRS, cache parity, bilingual anchors, codecs, and Gate-0."""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from git_cortex.cache import (
    compute_cache_checksum,
    fsrs_next_interval,
    fsrs_retrievability,
    open_readonly_cache,
    query_hybrid_walk,
    rebuild_cache,
    resolve_cache_path,
)
from git_cortex.gates import (
    scan_secrets_and_pii,
    scrub_secrets_and_pii,
    validate_single_line_note,
)
from git_cortex.models import (
    VSM_WINGS,
    DrawerRecord,
    EpistemicTier,
    FSRSState,
    HallType,
    TunnelEdge,
    _clean_field,
    decode_fsrs_note,
    decode_tunnel_note,
    encode_fsrs_note,
    encode_tunnel_note,
)
from git_cortex.plumbing import GitPlumbing, _normalize_notes_ref
from git_cortex.rust_bridge import (
    CONCEPT_ANCHORS_UK_EN,
    RustBridge,
    compute_simhash64,
    extract_concept_anchors,
    transliterate_kmu2010,
)


@given(
    elapsed=st.floats(min_value=0.0, max_value=10_000.0, allow_nan=False, allow_infinity=False),
    stability=st.floats(min_value=0.05, max_value=5_000.0, allow_nan=False, allow_infinity=False),
)
@settings(max_examples=200, deadline=None)
def test_property_fsrs_retrievability_bounds_and_monotonicity(
    elapsed: float, stability: float
) -> None:
    r = fsrs_retrievability(elapsed, stability)
    assert 0.0 <= r <= 1.0
    assert fsrs_retrievability(0.0, stability) == 1.0
    assert r >= fsrs_retrievability(elapsed + 1.0, stability)
    assert r <= fsrs_retrievability(elapsed, stability * 2.0)


@given(
    stability=st.floats(min_value=0.1, max_value=1_000.0, allow_nan=False, allow_infinity=False),
    target_r=st.floats(min_value=0.1, max_value=0.98, allow_nan=False, allow_infinity=False),
)
@settings(max_examples=200, deadline=None)
def test_property_fsrs_next_interval_inverse(stability: float, target_r: float) -> None:
    interval = fsrs_next_interval(stability, target_r)
    assert interval > 0.0
    recovered_r = fsrs_retrievability(interval, stability)
    assert recovered_r == pytest.approx(target_r, rel=1e-6)


@given(
    entries=st.lists(
        st.tuples(
            st.sampled_from(sorted(VSM_WINGS.keys())),
            st.text(
                alphabet=st.characters(
                    whitelist_categories=("Ll", "Lu", "Nd"),
                    whitelist_characters=" ",
                ),
                min_size=6,
                max_size=40,
            ),
        ),
        min_size=1,
        max_size=3,
    )
)
@settings(max_examples=6, deadline=None)
def test_property_deterministic_cache_delete_and_rebuild_parity(
    entries: list[tuple[str, str]],
) -> None:
    clean_entries = [
        (wing, txt.strip() or f"memory trace {idx}") for idx, (wing, txt) in enumerate(entries)
    ]
    with tempfile.TemporaryDirectory(prefix="gc_prop_cache_") as tmp_dir:
        repo = Path(tmp_dir) / "repo"
        plumbing = GitPlumbing(repo)
        plumbing.init_cortex_repo()
        for idx, (wing, content) in enumerate(clean_entries):
            plumbing.commit_drawer(
                DrawerRecord(
                    drawer_id=f"prop_{idx}",
                    wing=wing,
                    hall=HallType.METHODOLOGICAL,
                    room="prop_room",
                    content=f"deterministic artifact {idx} {content}",
                    aaak_cue=f"PROP:{idx}",
                )
            )

        with RustBridge(force_fallback=True) as bridge:
            res1 = rebuild_cache(plumbing, incremental=False, bridge=bridge, enable_qvec=True)
            assert res1["ok"] is True
            cache_path = resolve_cache_path(repo)
            chk1 = compute_cache_checksum(cache_path)
            hits1 = [
                h.sha for h in query_hybrid_walk(repo, clean_entries[0][1], top_k=5, bridge=bridge)
            ]

            cache_path.unlink()
            assert open_readonly_cache(cache_path) is None
            assert query_hybrid_walk(repo, clean_entries[0][1], top_k=5, bridge=bridge) == []
            assert not cache_path.exists()

            res2 = rebuild_cache(plumbing, incremental=False, bridge=bridge, enable_qvec=True)
            assert res2["ok"] is True
            chk2 = compute_cache_checksum(cache_path)
            hits2 = [
                h.sha for h in query_hybrid_walk(repo, clean_entries[0][1], top_k=5, bridge=bridge)
            ]
            assert chk1 == chk2
            assert hits1 == hits2


@given(text=st.text(min_size=0, max_size=120))
@settings(max_examples=200, deadline=None)
def test_property_kmu2010_and_concept_anchors_determinism(text: str) -> None:
    t1 = transliterate_kmu2010(text)
    t2 = transliterate_kmu2010(t1)
    assert t1 == t2

    kmu_alphabet = "АБВГҐДЕЄЖЗИІЇЙКЛМНОПРСТУФХЦЧШЩЬЮЯабвгґдеєжзиіїйклмнопрстуфхцчшщьюяЁёЪъЫыЭэ"
    cyr_only = "".join(ch for ch in text if ch in kmu_alphabet)
    cyr_translit = transliterate_kmu2010(cyr_only)
    assert not any(ch in kmu_alphabet for ch in cyr_translit)

    anchors = extract_concept_anchors(text)
    assert anchors == sorted(set(anchors))
    assert anchors == extract_concept_anchors(text.lower())
    if text.upper().lower() == text.lower():
        assert extract_concept_anchors(text.lower()) == extract_concept_anchors(text.upper())

    sh1 = compute_simhash64(text)
    sh2 = compute_simhash64(text)
    assert len(sh1) == 8
    assert sh1 == sh2


@given(
    prefix=st.sampled_from(sorted(k for k in CONCEPT_ANCHORS_UK_EN if len(k) >= 4)),
    suffix=st.text(
        alphabet="abcdefghijklmnopqrstuvwxyz",
        min_size=0,
        max_size=6,
    ),
)
@settings(max_examples=200, deadline=None)
def test_property_pfx4_anchor_recall_invariants(prefix: str, suffix: str) -> None:
    expected_id = CONCEPT_ANCHORS_UK_EN[prefix]
    inflected = f"{prefix}{suffix}"
    anchors = extract_concept_anchors(inflected)
    assert expected_id in anchors
    sh_a = compute_simhash64(prefix)
    sh_b = compute_simhash64(inflected)
    assert len(sh_a) == 8 and len(sh_b) == 8


@given(anchor_id=st.sampled_from(sorted(set(CONCEPT_ANCHORS_UK_EN.values()))))
@settings(max_examples=200, deadline=None)
def test_property_bilingual_concept_anchor_symmetry_and_rust_parity(anchor_id: int) -> None:
    uk_terms = [
        k
        for k, aid in CONCEPT_ANCHORS_UK_EN.items()
        if aid == anchor_id and any("\u0400" <= ch <= "\u04ff" for ch in k)
    ]
    en_terms = [k for k, aid in CONCEPT_ANCHORS_UK_EN.items() if aid == anchor_id and k.isascii()]
    if not uk_terms or not en_terms:
        return

    uk_phrase = uk_terms[0]
    en_phrase = en_terms[0]
    uk_anc = set(extract_concept_anchors(uk_phrase))
    en_anc = set(extract_concept_anchors(en_phrase))
    assert anchor_id in uk_anc
    assert anchor_id in en_anc
    assert uk_anc & en_anc

    docs = [
        {"id": "target", "text": f"{en_phrase} memory architecture"},
        {"id": "decoy", "text": "zqxjkv blorpflam quuxtwang"},
    ]
    with RustBridge() as rs, RustBridge(force_fallback=True) as py:
        r_res = rs.hybrid_recall(uk_phrase, docs, top_k=2)
        p_res = py.hybrid_recall(uk_phrase, docs, top_k=2)
        assert r_res["results"][0]["id"] == "target"
        assert p_res["results"][0]["id"] == "target"
        assert r_res["results"][0]["anchor_overlap"] == pytest.approx(
            p_res["results"][0]["anchor_overlap"]
        )


@given(
    noise=st.text(min_size=0, max_size=80),
    secret_kind=st.sampled_from(
        [
            "".join(("AKIA", "1234567890ABCDEF")),
            "".join(("sk-", "abcdefghijklmnop123456")),
            "".join(("ghp_", "abcdefghijklmnop123456")),
            "".join(("user", "@", "gmail.com")),
            "".join(("bot", "@", "service_bot")),
            "".join(("+380", "671234567")),
            "",
        ]
    ),
)
@settings(max_examples=200, deadline=None)
def test_property_gate0_scrub_idempotence(noise: str, secret_kind: str) -> None:
    combined = f"{noise} {secret_kind}".strip()
    once = scrub_secrets_and_pii(combined)
    twice = scrub_secrets_and_pii(once)
    assert once == twice
    assert scan_secrets_and_pii(once) == []

    field_once = _clean_field(combined)
    field_twice = _clean_field(field_once)
    assert field_once == field_twice
    assert "\x00" not in field_once and "\n" not in field_once and "|" not in field_once


@given(
    payload=st.text(
        alphabet=st.characters(codec="utf-8"),
        min_size=1,
        max_size=120,
    ),
    secret=st.text(
        alphabet=st.characters(whitelist_categories=("Ll", "Lu", "Nd"), whitelist_characters="-_"),
        min_size=4,
        max_size=32,
    ),
)
@settings(max_examples=200, deadline=None)
def test_property_operad_hmac_roundtrip_and_tamper_rejection(payload: str, secret: str) -> None:
    nodes = [{"id": "n0", "inputs": [], "outputs": ["Engram"], "taint": "T1"}]
    with RustBridge(force_fallback=True) as py:
        seal = py.seal_quipu(payload, secret=secret)
        sig = str(seal["hmac_sha256"])
        good = py.operad_verify(nodes, [], payload=payload, secret=secret, signature=sig)
        assert good["verified"] is True

        tampered_payload = payload + "X"
        bad_payload = py.operad_verify(
            nodes, [], payload=tampered_payload, secret=secret, signature=sig
        )
        assert bad_payload["verified"] is False

        tampered_sig = ("0" if sig[0] != "0" else "1") + sig[1:]
        bad_sig = py.operad_verify(
            nodes, [], payload=payload, secret=secret, signature=tampered_sig
        )
        assert bad_sig["verified"] is False

        bad_key = py.operad_verify(
            nodes, [], payload=payload, secret=secret + "_wrong", signature=sig
        )
        assert bad_key["verified"] is False


_VALID_GIT_REF_RE = re.compile(r"^refs/notes/workers/[A-Za-z0-9._-]+/[A-Za-z0-9._/-]+$")


@given(
    worker_id=st.text(min_size=1, max_size=60),
    notes_ref=st.text(
        alphabet=st.characters(whitelist_categories=("Ll", "Nd"), whitelist_characters="_-/"),
        min_size=0,
        max_size=32,
    ),
)
@settings(max_examples=200, deadline=None)
def test_property_worker_id_sanitization_git_ref_safe(worker_id: str, notes_ref: str) -> None:
    safe_suffix = re.sub(r"[^A-Za-z0-9._/-]+", "_", notes_ref).strip("./") or "tunnels"
    safe_suffix = re.sub(r"/+", "/", safe_suffix)
    safe_suffix = re.sub(r"\.{2,}", "_", safe_suffix).strip("./") or "tunnels"
    if safe_suffix.endswith(".lock"):
        safe_suffix = f"{safe_suffix}_s"

    normalized = _normalize_notes_ref(safe_suffix, worker_id=worker_id)
    assert normalized.startswith("refs/notes/workers/")
    assert ".." not in normalized
    assert not normalized.endswith("/")
    assert not normalized.endswith(".lock")
    assert "//" not in normalized
    shard = normalized.removeprefix("refs/notes/workers/").split("/", 1)[0]
    assert shard and not shard.startswith(".") and not shard.endswith(".lock")
    assert _VALID_GIT_REF_RE.match(normalized)


@given(
    weight=st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False),
    boundary=st.text(
        alphabet=st.characters(
            whitelist_categories=("Ll", "Nd"), whitelist_characters="_-|:\n\r\x00"
        ),
        min_size=1,
        max_size=24,
    ),
    stability=st.floats(min_value=0.1, max_value=500.0, allow_nan=False, allow_infinity=False),
)
@settings(max_examples=200, deadline=None)
def test_property_single_line_note_codecs_safe(
    weight: float, boundary: str, stability: float
) -> None:
    edge = TunnelEdge(
        src_sha="a" * 40,
        dst_sha="b" * 40,
        hall=HallType.FORMAL_ISOMORPHISM,
        boundary_object=boundary,
        weight=round(weight, 4),
        direction="bi",
        epistemic_tier=EpistemicTier.VERIFIED,
    )
    t_line = encode_tunnel_note(edge)
    assert validate_single_line_note(t_line) == []
    t_dec = decode_tunnel_note(t_line)
    assert t_dec.src_sha == edge.src_sha
    assert t_dec.dst_sha == edge.dst_sha
    assert t_dec.hall == edge.hall

    fsrs = FSRSState(sha="c" * 40, stability=round(stability, 4), reps=2, lapses=0)
    f_line = encode_fsrs_note(fsrs)
    assert validate_single_line_note(f_line) == []
    f_dec = decode_fsrs_note(f_line)
    assert f_dec.sha == fsrs.sha
    assert f_dec.stability == pytest.approx(fsrs.stability, rel=1e-4)


_BMP_SAFE_CHARS = st.characters(max_codepoint=0xFFFF, blacklist_categories=("Cs",))


@pytest.mark.fuzz_long
@given(
    query=st.text(alphabet=_BMP_SAFE_CHARS, min_size=1, max_size=60),
    doc_texts=st.lists(
        st.text(alphabet=_BMP_SAFE_CHARS, min_size=1, max_size=80), min_size=1, max_size=8
    ),
    strength=st.floats(min_value=0.1, max_value=3.0, allow_nan=False, allow_infinity=False),
)
@settings(max_examples=50, deadline=None)
def test_fuzz_long_rust_vs_python_differential_parity(
    query: str, doc_texts: list[str], strength: float
) -> None:
    docs = [{"id": f"doc_{idx}", "text": txt} for idx, txt in enumerate(doc_texts)]
    nodes = [{"id": "n0", "inputs": [], "outputs": ["X"], "taint": "T0"}]
    with RustBridge(force_fallback=False) as rs, RustBridge(force_fallback=True) as py:
        r_recall = rs.hybrid_recall(query, docs, top_k=5)
        p_recall = py.hybrid_recall(query, docs, top_k=5)
        assert [row["id"] for row in r_recall.get("results", [])] == [
            row["id"] for row in p_recall.get("results", [])
        ]

        r_sae = rs.sae_steer(query, profile="agudeza", sparsity_k=5, strength=strength)
        p_sae = py.sae_steer(query, profile="agudeza", sparsity_k=5, strength=strength)
        assert r_sae["top_indices"] == p_sae["top_indices"]

        assert rs.seal_quipu(query)["quipu_knot"] == py.seal_quipu(query)["quipu_knot"]
        assert rs.operad_verify(nodes, [], signature="")["verified"] is False
        assert py.operad_verify(nodes, [], signature="")["verified"] is False
        fuzz_msg = f"fuzz:{len(query)}"
        fuzz_key = "fuzz-key"
        sig = str(rs.seal_quipu(fuzz_msg, secret=fuzz_key)["hmac_sha256"])
        assert (
            rs.operad_verify(nodes, [], payload=fuzz_msg, secret=fuzz_key, signature=sig)[
                "verified"
            ]
            is True
        )
        assert (
            py.operad_verify(nodes, [], payload=fuzz_msg, secret=fuzz_key, signature=sig)[
                "verified"
            ]
            is True
        )
