"""write_catalog keeps presets the build has no source for."""

from __future__ import annotations

import gzip
import importlib.util
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "build_preset_catalog", REPO_ROOT / "scripts" / "build_preset_catalog.py"
)
catalog = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(catalog)


def _paper(prefix: str) -> dict:
    return {"id": f"{prefix}_p1", "title": f"{prefix} paper", "tier": "poster"}


def test_write_catalog_keeps_presets_it_did_not_rebuild(tmp_path, monkeypatch) -> None:
    output = tmp_path / "presets"
    output.mkdir()
    for name in ("iclr_2025.json.gz", "miccai_2025.json.gz"):
        (output / name).write_bytes(gzip.compress(b"[]", mtime=0))
    manifest = {
        "version": "1.0",
        "generated_at": "2026-01-01T00:00:00+00:00",
        "total_conferences": 2,
        "total_papers": 2,
        "presets": [
            {"key": "iclr_2025", "venue": "ICLR", "slug": "iclr", "year": 2025, "domain": "AI",
             "count": 1, "direct_pdf_count": 0, "tiers": {"poster": 1}, "source": "paperlist",
             "filename": "iclr_2025.json.gz", "size_bytes": 20, "sha256": "0" * 64},
            {"key": "miccai_2025", "venue": "MICCAI", "slug": "miccai", "year": 2025, "domain": "Medical",
             "count": 1, "direct_pdf_count": 0, "tiers": {"poster": 1}, "source": "paperlist",
             "filename": "miccai_2025.json.gz", "size_bytes": 20, "sha256": "1" * 64},
        ],
    }
    (output / "manifest.json").write_text(json.dumps(manifest))

    monkeypatch.setattr(catalog, "OUTPUT", output)
    catalog.write_catalog([("ICLR", "iclr", 2025, "AI", "paperlist", [_paper("iclr")])])

    assert (output / "miccai_2025.json.gz").exists(), "an unrebuilt preset was deleted"
    written = json.loads((output / "manifest.json").read_text())
    assert [p["key"] for p in written["presets"]] == ["iclr_2025", "miccai_2025"]
    assert written["total_conferences"] == 2


def test_repository_presets_have_no_orphans() -> None:
    manifest = json.loads((REPO_ROOT / "data" / "presets" / "manifest.json").read_text())
    files = {p.name for p in (REPO_ROOT / "data" / "presets").glob("*.json.gz")}
    listed = {p["filename"] for p in manifest["presets"]}
    assert files - listed == set()


def test_metadata_preserves_award_name_and_orig_tier() -> None:
    award = catalog.metadata(
        "NSDI2026",
        {"id": "zhang-zhaochen"},
        "OSCAR: Congestion Control",
        "award",
        urls=("https://www.usenix.org/system/files/nsdi26-zhang-zhaochen.pdf",),
        award_name="Outstanding Paper",
        orig_tier="oral",
    )
    assert award["award_name"] == "Outstanding Paper"
    assert award["orig_tier"] == "oral"

    scrubbed = catalog.metadata(
        "NSDI2026",
        {"id": "p2"},
        "Regular Networking Paper",
        "main",
        award_name="https://evil.example.com/award",
        orig_tier="invalid_tier",
    )
    assert "award_name" not in scrubbed
    assert "orig_tier" not in scrubbed


def test_parse_usenix_nsdi_schedule_awards_keynote_and_abstract() -> None:
    html = """
    <article class="node node-paper view-mode-schedule">
      <h2><a href="/conference/nsdi26/presentation/keynote-vahdat">The Physics of Thought</a></h2>
      <div class="field field-name-field-paper-description"><div class="field-items"><div class="field-item odd">
        <p>Keynote talk without a proceedings PDF icon.</p>
      </div></div></div>
    </article>
    <article class="node node-paper view-mode-schedule">
      <h2><a href="/conference/nsdi26/presentation/zhang-zhaochen">OSCAR: O(1)-Step Convergence</a></h2>
      <p><strong><em>Awarded Outstanding Paper!</em></strong></p>
      <span class="usenix-schedule-media pdf"><a href="/conference/nsdi26/presentation/zhang-zhaochen">PDF</a></span>
      <div class="field field-name-field-paper-description"><div class="field-items"><div class="field-item odd">
        <p>We design a congestion control protocol for RDMA datacenter networks.</p>
      </div></div></div>
    </article>
    <article class="node node-paper view-mode-schedule">
      <h2><a href="/conference/nsdi26/presentation/zhu-jingyuan">Detecting Archived Web Errors</a></h2>
      <p><strong><em>Community Award Winner!</em></strong></p>
      <span class="usenix-schedule-media pdf"><a href="/conference/nsdi26/presentation/zhu-jingyuan">PDF</a></span>
      <div class="field field-name-field-paper-description"><div class="field-items"><div class="field-item odd">
        <p>Large-scale Internet measurement using HTTP and DNS telemetry.</p>
      </div></div></div>
    </article>
    <article class="node node-paper view-mode-schedule">
      <h2><a href="/conference/nsdi26/presentation/regular-paper">Fast eBPF Packet Processing</a></h2>
      <span class="usenix-schedule-media pdf"><a href="/conference/nsdi26/presentation/regular-paper">PDF</a></span>
      <div class="field field-name-field-paper-description"><div class="field-items"><div class="field-item odd">
        <p>Zero-copy SmartNIC packet scheduling for cloud networks.</p>
      </div></div></div>
    </article>
    """
    parsed = catalog.parse_usenix_nsdi_schedule(html, 2026)
    assert set(parsed.keys()) == {
        "/conference/nsdi26/presentation/zhang-zhaochen",
        "/conference/nsdi26/presentation/zhu-jingyuan",
        "/conference/nsdi26/presentation/regular-paper",
    }
    title, tier, award_name, abstract = parsed["/conference/nsdi26/presentation/zhang-zhaochen"]
    assert title == "OSCAR: O(1)-Step Convergence"
    assert tier == "award"
    assert award_name == "Outstanding Paper"
    assert "congestion control" in abstract

    _, tier_c, award_c, _ = parsed["/conference/nsdi26/presentation/zhu-jingyuan"]
    assert (tier_c, award_c) == ("award", "Community Award")

    _, tier_r, award_r, _ = parsed["/conference/nsdi26/presentation/regular-paper"]
    assert (tier_r, award_r) == ("main", "")


def test_extract_usenix_final_pdf_skips_slides_prepub_and_errata() -> None:
    html_with_wrapper = """
    <div class="field field-name-field-presentation-pdf"><div class="field-items"><div class="field-item odd">
      <a href="/system/files/conference/nsdi26/nsdi26spring_zhang_prepub.pdf">Prepub</a>
      <a href="https://www.usenix.org/system/files/nsdi26-errata-zhang-zhihao.pdf">Errata</a>
      <a href="https://www.usenix.org/system/files/nsdi26_slides-zhang-zhihao.pdf">Slides</a>
    </div></div></div>
    <div class="field field-name-field-final-paper-pdf"><div class="field-items"><div class="field-item odd">
      <a href="/system/files/nsdi26-zhang-zhihao.pdf">Final PDF</a>
    </div></div></div>
    """
    assert (
        catalog.extract_usenix_final_pdf(html_with_wrapper, 2026)
        == "https://www.usenix.org/system/files/nsdi26-zhang-zhihao.pdf"
    )

    html_fallback = """
    <a href="https://www.usenix.org/system/files/nsdi25-errata-foo.pdf">Errata</a>
    <a href="https://www.usenix.org/system/files/nsdi25_slides-foo.pdf">Slides</a>
    <a href="https://www.usenix.org/system/files/nsdi25-foo.pdf">Paper</a>
    """
    assert (
        catalog.extract_usenix_final_pdf(html_fallback, 2025)
        == "https://www.usenix.org/system/files/nsdi25-foo.pdf"
    )


def test_networking_keywords_extracts_clean_domain_terms() -> None:
    kws = catalog.networking_keywords(
        "Fast RDMA Congestion Control with SmartNICs",
        "Visit https://example.org/code or email alice@univ.edu. We use eBPF, P4, QUIC, and BGP telemetry.",
    )
    lower = kws.lower()
    for term in ("rdma", "congestion control", "smartnic", "ebpf", "quic", "bgp"):
        assert term in lower
    assert "example" not in lower
    assert "alice" not in lower


def test_parse_sigcomm_2025_program_excludes_shorts_and_keeps_areas() -> None:
    html = """
    <table>
      <tr><td id="session-hardware">10:50 — 12:10 | Hardware Session Chair: Kai Chen</td></tr>
      <tr><td><a href="https://dl.acm.org/doi/10.1145/3718958.3750510">PDF</a></td></tr>
      <tr><td id="session-shorts">16:30 — 17:15 | Shorts Session Chair: George Porter</td></tr>
      <tr><td><a href="https://dl.acm.org/doi/10.1145/3718958.3750467">Short PDF</a></td></tr>
      <tr><td id="session-measurements">10:50 — 12:10 | Measurements Session Chair: Alex Snoeren</td></tr>
      <tr><td><a href="https://dl.acm.org/doi/10.1145/3718958.3754350">PDF</a></td></tr>
    </table>
    """
    parsed = catalog.parse_sigcomm_2025_program(html)
    assert parsed == {
        "10.1145/3718958.3750510": "Hardware",
        "10.1145/3718958.3754350": "Measurements",
    }


def test_parse_sigcomm_2026_program_excludes_invited_and_ccr() -> None:
    html = """
    <table><tr>
      <td>
        <p><strong>Research Session 1: LLM Inference &amp; Serving</strong></p>
        <p><b class=paper-title data-pdf=https://dl.acm.org/doi/10.1145/3789240.3829139>KVServe</b></p>
        <p><b class=paper-title data-pdf="https://dl.acm.org/doi/10.1145/3806097.3806099">CCR Paper</b></p>
        <p><b class=paper-title>Invited Talk Without DOI</b></p>
      </td>
      <td>
        <p><strong>Experience Session 2: Content Delivery &amp; Video Streaming</strong></p>
        <p><b class="paper-title" data-pdf="https://dl.acm.org/doi/10.1145/3789240.3829111">Presto</b></p>
      </td>
    </tr></table>
    """
    parsed = catalog.parse_sigcomm_2026_program(html)
    assert parsed == {
        "10.1145/3789240.3829139": "LLM Inference & Serving",
        "10.1145/3789240.3829111": "Content Delivery & Video Streaming",
    }


def test_order_oa_pdf_urls_and_sigcomm_year_filtering(monkeypatch) -> None:
    ordered = catalog.order_oa_pdf_urls(
        [
            {"is_oa": True, "pdf_url": "https://dl.acm.org/doi/pdf/10.1145/3718958.3754350"},
            {"is_oa": True, "pdf_url": "https://vtechworks.lib.vt.edu/bitstreams/abc/download"},
            {"is_oa": True, "pdf_url": "https://arxiv.org/pdf/2504.19058"},
        ],
        prefer_non_acm=True,
    )
    assert ordered == [
        "https://arxiv.org/pdf/2504.19058",
        "https://vtechworks.lib.vt.edu/bitstreams/abc/download",
        "https://dl.acm.org/doi/pdf/10.1145/3718958.3754350",
    ]

    # Mock SIGCOMM 2025 end-to-end with 25 main DOIs (including award + arXiv + inst repo) + 1 excluded short
    main_dois = ["10.1145/3718958.3754350", "10.1145/3718958.3750510"] + [
        f"10.1145/3718958.3750{i:03d}" for i in range(100, 123)
    ]
    rows = ['<tr><td id="session-measurements">10:50 — 12:10 | Measurements Session Chair: X</td></tr>']
    rows.extend(f'<tr><td><a href="https://dl.acm.org/doi/{d}">PDF</a></td></tr>' for d in main_dois)
    rows.append('<tr><td id="session-shorts">16:30 — 17:15 | Shorts Session Chair: Y</td></tr>')
    rows.append('<tr><td><a href="https://dl.acm.org/doi/10.1145/3718958.3750467">Short</a></td></tr>')
    html = f"<table>{''.join(rows)}</table>"

    class _FakeResp:
        text = html
        encoding = "utf-8"

        def raise_for_status(self):
            return None

    def _work(idx, doi, title, best_oa, extra_locs):
        return {
            "id": f"https://openalex.org/W{idx}",
            "title": title,
            "doi": f"https://doi.org/{doi}",
            "type": "conference-paper",
            "primary_location": {"source": {"id": f"https://openalex.org/{catalog.SIGCOMM_OPENALEX_SOURCE}"}},
            "best_oa_location": best_oa,
            "locations": [best_oa, *extra_locs],
            "keywords": [{"display_name": "Computer Networks"}],
            "concepts": [],
        }

    fake_works = [
        _work(
            1,
            "10.1145/3718958.3754350",
            "Edge Caching as Differentiation",
            {"is_oa": True, "pdf_url": "https://dl.acm.org/doi/pdf/10.1145/3718958.3754350"},
            [{"is_oa": True, "pdf_url": "https://vtechworks.lib.vt.edu/bitstreams/abc/download"}],
        ),
        _work(
            2,
            "10.1145/3718958.3750510",
            "Mosaic: Optical-Copper Fabric",
            {"is_oa": True, "pdf_url": "https://dl.acm.org/doi/pdf/10.1145/3718958.3750510"},
            [{"is_oa": True, "pdf_url": "https://arxiv.org/pdf/2501.00001", "landing_page_url": "https://arxiv.org/abs/2501.00001"}],
        ),
        _work(
            999,
            "10.1145/3718958.3750467",
            "Excluded Short Paper",
            {"is_oa": True, "pdf_url": "https://dl.acm.org/doi/pdf/10.1145/3718958.3750467"},
            [],
        ),
    ]
    for k, doi in enumerate(main_dois[2:], start=3):
        fake_works.append(
            _work(
                k,
                doi,
                f"SIGCOMM Main Paper {k}",
                {"is_oa": True, "pdf_url": f"https://dl.acm.org/doi/pdf/{doi}"},
                [],
            )
        )

    monkeypatch.setattr(catalog.requests, "get", lambda *a, **kw: _FakeResp())
    monkeypatch.setattr(catalog, "openalex_works", lambda source, year, **kw: iter(fake_works))

    venue, slug, year, domain, _, papers = catalog.sigcomm_year(2025, source=catalog.SIGCOMM_OPENALEX_SOURCE)
    assert (venue, slug, year, domain) == ("SIGCOMM", "sigcomm", 2025, "Networking")
    assert len(papers) == 25
    by_doi = {p["doi"]: p for p in papers}
    assert "10.1145/3718958.3750467" not in by_doi
    assert by_doi["10.1145/3718958.3754350"]["tier"] == "award"
    assert by_doi["10.1145/3718958.3754350"]["award_name"] == "Best Student Paper"
    assert by_doi["10.1145/3718958.3754350"]["pdf_url"] == "https://vtechworks.lib.vt.edu/bitstreams/abc/download"
    assert by_doi["10.1145/3718958.3754350"]["area"] == "Measurements"
    assert by_doi["10.1145/3718958.3750510"]["tier"] == "award"
    assert by_doi["10.1145/3718958.3750510"]["award_name"] == "Best Paper"
    assert by_doi["10.1145/3718958.3750510"]["pdf_url"] == "https://arxiv.org/pdf/2501.00001"
    assert by_doi["10.1145/3718958.3750510"]["arxiv_id"] == "2501.00001"
