"""GreenTrak by OSH Ventures: Streamlit front end for the climate evidence checker."""
from __future__ import annotations

import io
import os
from pathlib import Path

import pandas as pd
import streamlit as st

from greentrak import theme
from greentrak.columns import DataFileError
from greentrak.engine import run_assessment
from greentrak.enrich import enrich
from greentrak.indexes import compare, lists_from_files
from greentrak.report import LIMITATIONS, rows, to_json, to_markdown
from greentrak.sbti import load_sbti
from greentrak.scoring import CLAIMS, DIMENSIONS, MQ_AMBER_AT, MQ_GREEN_AT
from greentrak.tpi import CP_LABELS, load_tpi
from greentrak.universe import from_file, from_text

st.set_page_config(page_title="GreenTrak by OSH Ventures", layout="wide")
st.markdown(theme.css_block(), unsafe_allow_html=True)

DATA_DIR = Path(__file__).parent / "data"
SBTI_SOURCE_URL = "sciencebasedtargets.org/target-dashboard"
TPI_SOURCE_URL = "transitionpathwayinitiative.org"
RAG_ICONS = {"GREEN": "\U0001F7E2", "AMBER": "\U0001F7E0", "RED": "\U0001F534", "NA": "⚪"}


# ------------------------------------------------------------------ data loading
@st.cache_data(show_spinner=False)
def cached_sbti(raw: bytes, name: str):
    return load_sbti(io.BytesIO(raw), name)


@st.cache_data(show_spinner=False)
def cached_tpi(files: tuple):
    return load_tpi([io.BytesIO(raw) for raw, _ in files], [name for _, name in files])


@st.cache_resource
def lookup_cache() -> dict:
    """Shared across reruns, so a company looked up once is not requested again this session."""
    return {}


def figi_key() -> str:
    """Optional free OpenFIGI key from Streamlit secrets or the environment. Never entered in the page."""
    try:
        value = st.secrets.get("OPENFIGI_API_KEY", "")
    except Exception:
        value = ""
    return str(value or os.environ.get("OPENFIGI_API_KEY", ""))


def folder_files(prefix: str) -> list:
    if not DATA_DIR.exists():
        return []
    return sorted(p for p in DATA_DIR.iterdir()
                  if p.name.lower().startswith(prefix) and p.suffix.lower() in (".xlsx", ".csv"))


def gather(uploaded, prefix: str) -> list:
    """Uploaded files win. Otherwise use any matching files committed in the data folder."""
    if uploaded:
        files = uploaded if isinstance(uploaded, list) else [uploaded]
        return [(f.getvalue(), f.name) for f in files]
    return [(p.read_bytes(), p.name) for p in folder_files(prefix)]


# ---------------------------------------------------------------------- sidebar
st.sidebar.markdown(theme.sidebar_brand(), unsafe_allow_html=True)

st.sidebar.markdown("**1. Evidence data**")
sbti_upload = st.sidebar.file_uploader("SBTi target dashboard (.xlsx or .csv)", type=["xlsx", "csv"], key="sbti")
tpi_upload = st.sidebar.file_uploader("TPI company data (.xlsx or .csv, one or two files)", type=["xlsx", "csv"],
                                      accept_multiple_files=True, key="tpi")

st.sidebar.markdown("**2. Companies to assess**")
list_mode = st.sidebar.radio("List source", ["Upload a list", "Paste names or ISINs"], label_visibility="collapsed")
list_upload, pasted = None, ""
if list_mode == "Upload a list":
    list_upload = st.sidebar.file_uploader("Company list (.xlsx or .csv)", type=["xlsx", "csv"], key="universe",
                                           help="Needs a company name or ISIN column. A weight column is optional.")
else:
    pasted = st.sidebar.text_area("One company per line", height=150,
                                  placeholder="Shell plc, 8.4\nGB00B03MLX29\nUnilever",
                                  help="A name or an ISIN per line, with an optional weight after a comma.")

st.sidebar.markdown("**3. Claim to test (optional)**")
claim_label = st.sidebar.selectbox("Claim", ["None"] + list(CLAIMS.values()), label_visibility="collapsed")
claim_key = next((k for k, v in CLAIMS.items() if v == claim_label), None)
use_weights = st.sidebar.checkbox("Weight results by the list's weights", value=True)
look_up = st.sidebar.checkbox(
    "Fill missing LEIs and names from GLEIF and OpenFIGI", value=False,
    help="Looks up companies that have an ISIN, using free open services. Only blanks are filled, and each added "
         "identifier is labelled with its source. It needs internet access and takes a few seconds per ten companies.")
run_clicked = st.sidebar.button("Assess", type="primary")

st.sidebar.markdown("**4. Compare several lists (optional)**")
compare_uploads = st.sidebar.file_uploader(
    "One file per index or portfolio", type=["xlsx", "csv"], accept_multiple_files=True, key="compare",
    help="Each file is rated against the same evidence files, so you can see which index has the most climate evidence.")
compare_clicked = st.sidebar.button("Compare lists")

# ------------------------------------------------------------------------- main
st.markdown(theme.hero(), unsafe_allow_html=True)

sbti = tpi = None
problems = []
sbti_files = gather(sbti_upload, "sbti")
tpi_files = gather(tpi_upload, "tpi")
if sbti_files:
    try:
        sbti = cached_sbti(*sbti_files[0])
    except DataFileError as error:
        problems.append(f"SBTi file: {error}")
if tpi_files:
    try:
        tpi = cached_tpi(tuple(tpi_files))
    except DataFileError as error:
        problems.append(f"TPI file: {error}")
for message in problems:
    st.error(message)

if sbti is None and tpi is None:
    st.markdown("#### What you need to get started")
    st.write("GreenTrak works on real evidence only. Download the two public files, add them in the sidebar, "
             "then give it a list of companies.")
    a, b, c = st.columns(3)
    a.markdown(theme.step_card("STEP 1", "SBTi target data",
                               f"Download the target dashboard data from {SBTI_SOURCE_URL}. It shows which companies "
                               "have validated science based targets or commitments."), unsafe_allow_html=True)
    b.markdown(theme.step_card("STEP 2", "TPI company data",
                               f"Download the company data from {TPI_SOURCE_URL}. It adds climate governance levels "
                               "and, for some sectors, an emissions pathway benchmark."), unsafe_allow_html=True)
    c.markdown(theme.step_card("STEP 3", "Your company list",
                               "Upload a list of constituents from any index or portfolio, or paste names and ISINs. "
                               "An ISIN column gives the most reliable matching."), unsafe_allow_html=True)
    st.caption("Files committed to the data folder of this app are loaded automatically. Check each provider's terms "
               "of use before publishing their data in a public repository.")
    st.stop()

chips = []
if sbti is not None:
    chips.append(f"SBTi: {len(sbti.table):,} companies")
if tpi is not None:
    chips.append(f"TPI: {tpi.mq_count:,} governance, {tpi.cp_count:,} pathway")
st.markdown(" ".join(f'<span class="ot-chip">{c}</span>' for c in chips), unsafe_allow_html=True)
for source in (sbti, tpi):
    for warning in (source.warnings if source else []):
        st.warning(warning)

if run_clicked:
    try:
        if list_mode == "Upload a list":
            if list_upload is None:
                raise DataFileError("Upload a company list, or switch to pasting names.")
            entries = from_file(io.BytesIO(list_upload.getvalue()), list_upload.name)
        else:
            entries = from_text(pasted)
        lookup_info = None
        if look_up:
            bar = st.progress(0.0, text="Looking up identifiers...")
            entries, report = enrich(entries, api_key=figi_key(), cache=lookup_cache(), progress=bar.progress)
            bar.empty()
            lookup_info = report.to_dict()
        with st.spinner("Matching and rating companies..."):
            st.session_state["inputs"] = {"entries": entries, "claim_key": claim_key, "use_weights": use_weights,
                                          "lookup_info": lookup_info}
            st.session_state["confirmed"] = set()
            st.session_state["run"] = run_assessment(entries, sbti, tpi, claim_key, use_weights, lookup_info)
    except DataFileError as error:
        st.session_state.pop("run", None)
        st.error(str(error))

def compare_panel(rows):
    st.markdown("##### Climate evidence across lists")
    table = pd.DataFrame(rows)
    percent_cols = [c for c in table.columns if c not in ("List", "Companies", "Weighted", "Matches to confirm")]
    shown = table.copy()
    for col in percent_cols:
        shown[col] = (shown[col] * 100).round(0).astype(int).astype(str) + "%"
    shown["Weighted"] = shown["Weighted"].map({True: "yes", False: "no"})
    st.dataframe(shown, width="stretch", hide_index=True)
    st.bar_chart(table.set_index("List")[["Validated target", "Committed only"]] * 100, horizontal=True)
    st.caption("Shares are of companies in each list (weighted where every company has a weight). "
               "'Name unclear' means a bare name matched several companies, so an ISIN column would raise coverage. "
               "Absence from SBTi is a gap in evidence, not proof of no climate action.")
    st.download_button("Download comparison (CSV)", table.to_csv(index=False), file_name="greentrak_comparison.csv",
                       mime="text/csv")


if compare_clicked:
    if not compare_uploads:
        st.error("Add at least one list file under 'Compare several lists'.")
    else:
        with st.spinner("Comparing lists..."):
            lists, bad = lists_from_files([(f.name, f.getvalue()) for f in compare_uploads])
            st.session_state["compare"] = {"rows": compare(lists, sbti, tpi, use_weights) if lists else [], "problems": bad}
comparison = st.session_state.get("compare")
for problem in (comparison or {}).get("problems", []):
    st.warning(problem)

run = st.session_state.get("run")
if run is None and comparison and comparison["rows"]:
    compare_panel(comparison["rows"])
if run is None:
    st.info("Add your company list in the sidebar, then select **Assess**.")
    st.stop()

summary = run["summary"]
assessments = run["assessments"]
basis = "Weighted by supplied weights" if summary["weighted"] else "Equal weighted"
st.markdown(theme.run_header(summary["count"], basis, run["generated_at"],
                             [f"SBTi data: {run['sbti_vintage'] or 'date not stated'}",
                              f"TPI data: {run['tpi_vintage'] or 'date not stated'}"]), unsafe_allow_html=True)

counts = summary["overall_counts"]
cards = st.columns(4)
for column, (label, value, colour) in zip(cards, [
    ("Green", counts.get("GREEN", 0), theme.RAG_COLOURS["GREEN"]),
    ("Amber", counts.get("AMBER", 0), theme.RAG_COLOURS["AMBER"]),
    ("Red", counts.get("RED", 0), theme.RAG_COLOURS["RED"]),
    ("Matches to confirm", summary["needs_check"], theme.CAUTION),
]):
    column.markdown(theme.stat_card(label, value, colour), unsafe_allow_html=True)
st.write("")

tab_names = ["Overview", "Companies", "Company detail", "Coverage", "Method and export"]
has_comparison = bool(comparison and comparison["rows"])
if has_comparison:
    tab_names.append("List comparison")
tabs = st.tabs(tab_names)
tab_overview, tab_companies, tab_detail, tab_coverage, tab_method = tabs[:5]
if has_comparison:
    with tabs[5]:
        compare_panel(comparison["rows"])

with tab_overview:
    st.markdown("##### Evidence across the list")
    st.markdown(
        theme.share_bar("Validated SBTi target", summary["share_validated"], theme.RAG_COLOURS["GREEN"])
        + theme.share_bar("Committed, not yet validated", summary["share_committed"], theme.RAG_COLOURS["AMBER"])
        + theme.share_bar("Target lapsed or removed", summary["share_lapsed"], theme.RAG_COLOURS["RED"])
        + theme.share_bar("No SBTi record", summary["share_no_sbti"], theme.RAG_COLOURS["NA"],
                          "Not a pass. Absence from the SBTi list is not proof of no climate action.")
        + theme.share_bar("Has a TPI governance assessment", summary["share_with_mq"], theme.CLAY)
        + theme.share_bar("Has a TPI emissions pathway benchmark", summary["share_with_cp"], theme.CLAY,
                          "TPI benchmarks only some high emitting sectors."),
        unsafe_allow_html=True,
    )
    shares = summary["overall_share"]
    st.markdown("##### Overall rating share")
    st.markdown(
        theme.share_bar("Green", shares["GREEN"], theme.RAG_COLOURS["GREEN"])
        + theme.share_bar("Amber", shares["AMBER"], theme.RAG_COLOURS["AMBER"])
        + theme.share_bar("Red", shares["RED"], theme.RAG_COLOURS["RED"])
        + theme.share_bar("Not rated", shares["NA"], theme.RAG_COLOURS["NA"],
                          "Nothing could be rated, for example because a name matched several companies."),
        unsafe_allow_html=True,
    )
    if claim_key:
        verdicts = pd.Series([a.claim["verdict"] for a in assessments if a.claim]).value_counts()
        st.markdown(f"##### Claim tested: {CLAIMS[claim_key]}")
        st.dataframe(verdicts.rename("Companies").to_frame(), width="stretch")

with tab_companies:
    table = pd.DataFrame(rows(assessments))
    left, right = st.columns([2, 1])
    search = left.text_input("Search company", placeholder="Type part of a name")
    picked = right.multiselect("Overall rating", ["GREEN", "AMBER", "RED", "NA"], default=["GREEN", "AMBER", "RED", "NA"])
    view = table[table["Overall"].isin(picked)]
    if search:
        view = view[view["Company"].str.contains(search, case=False, na=False)]
    st.dataframe(view, width="stretch", hide_index=True)
    st.download_button("Download table (CSV)", view.to_csv(index=False), file_name="greentrak_companies.csv",
                       mime="text/csv")

with tab_detail:
    labels = [a.entry.label for a in assessments]
    choice = st.selectbox("Company", range(len(labels)), format_func=lambda i: labels[i])
    a = assessments[choice]
    sbti_rec, tpi_rec = a.sbti or {}, a.tpi or {}
    st.markdown(theme.company_title(a.entry.label, [a.entry.isin, sbti_rec.get("sector") or tpi_rec.get("sector", ""),
                                                    f"SBTi: {sbti_rec.get('state', 'no record')}"]),
                unsafe_allow_html=True)
    columns = st.columns([1.3, 1, 1, 1, 1])
    columns[0].markdown(theme.rag_card("Overall", a.overall, a.overall_reasons, overall=True), unsafe_allow_html=True)
    for column, (key, _label) in zip(columns[1:], DIMENSIONS):
        item = a.dimensions[key]
        column.markdown(theme.rag_card(item["label"], item["rag"], item["reasons"]), unsafe_allow_html=True)
    st.write("")
    if a.claim:
        st.markdown(theme.verdict_card(a.claim["verdict"], a.claim["claim"], a.claim["detail"]), unsafe_allow_html=True)
    for note in a.notes:
        st.markdown(theme.note_card(note), unsafe_allow_html=True)
    with st.expander("Evidence behind these ratings"):
        st.write("SBTi record" if a.sbti else "No SBTi record")
        if a.sbti:
            st.json({k: v for k, v in a.sbti.items() if v not in ("", None)})
        st.write("TPI record" if a.tpi else "No TPI record")
        if a.tpi:
            st.json({k: v for k, v in a.tpi.items() if v not in ("", None) and v == v})

with tab_coverage:
    st.markdown("##### How well the list matched the data")
    total = max(summary["count"], 1)
    st.markdown(
        theme.share_bar("Found in SBTi data", summary["matched_sbti"] / total, theme.CLAY)
        + theme.share_bar("Found in TPI data", summary["matched_tpi"] / total, theme.CLAY),
        unsafe_allow_html=True,
    )
    method_rows = []
    for a in assessments:
        method_rows.append({"Company": a.entry.label, "SBTi match": a.sbti_match.method, "SBTi score": a.sbti_match.score,
                            "TPI match": a.tpi_match.method, "TPI score": a.tpi_match.score})
    methods = pd.DataFrame(method_rows)
    check = methods[methods["SBTi match"].isin(["name_fuzzy", "name_confirmed"]) | methods["TPI match"].isin(["name_fuzzy", "name_confirmed"])
                    | (methods["SBTi match"] == "ambiguous") | (methods["TPI match"] == "ambiguous")]
    suggestions = [{"Company": a.entry.label, "Source": src.upper(), "Possible match": name, "Accept": False}
                   for a in assessments for src, name in a.suggested.items()]
    if suggestions:
        st.markdown("##### Possible matches waiting for you")
        st.caption("These companies were found on part of the name only, so their evidence is not used until you accept "
                   "the match. Accept only if it is the same company.")
        edited = st.data_editor(pd.DataFrame(suggestions), hide_index=True, width="stretch", key="suggestions",
                                disabled=["Company", "Source", "Possible match"])
        if st.button("Use the accepted matches"):
            accepted = {(row["Company"].strip().lower(), row["Source"].lower())
                        for _, row in edited.iterrows() if row["Accept"]}
            if accepted and "inputs" in st.session_state:
                st.session_state["confirmed"] = st.session_state.get("confirmed", set()) | accepted
                i = st.session_state["inputs"]
                st.session_state["run"] = run_assessment(i["entries"], sbti, tpi, i["claim_key"], i["use_weights"],
                                                         i["lookup_info"], confirmed=st.session_state["confirmed"])
                st.rerun()
    if len(check):
        st.markdown("##### Matches to confirm")
        st.dataframe(check, width="stretch", hide_index=True)
        st.caption("These matched on similar names, not identifiers, or had several similar names. Adding an ISIN to "
                   "your list removes the doubt.")
    unmatched = methods[(methods["SBTi match"] == "none") & (methods["TPI match"] == "none")]
    if len(unmatched):
        st.markdown("##### Not found in either source")
        st.dataframe(unmatched[["Company"]], width="stretch", hide_index=True)
    info = run.get("enrichment")
    if info:
        st.markdown("##### Identifier lookup")
        st.write(f"{info['checked']} ISINs checked. LEIs added: {info['lei_added']}. Names added: "
                 f"{info['names_added']}. Tickers added: {info['tickers_added']}. "
                 f"{info['skipped_no_isin']} companies had no ISIN and were left as supplied.")
        if info["lei_lapsed"]:
            st.caption(f"{info['lei_lapsed']} of the LEIs found are not in an issued state, so the registration may be out of date.")
        for problem in info["errors"]:
            st.warning(problem)
        st.caption("Sources: GLEIF (open data, CC0) and OpenFIGI. Added identifiers are labelled in the table export.")
    with st.expander("How each file was read"):
        if sbti is not None:
            st.write(f"SBTi file: {sbti.filename or 'uploaded file'}, {sbti.rows_in:,} rows read")
            st.json({k: v for k, v in sbti.mapping.items() if v})
        if tpi is not None:
            for name, mapping in zip(tpi.filenames, tpi.mappings):
                st.write(f"TPI file: {name or 'uploaded file'}")
                st.json({k: v for k, v in mapping.items() if v})

with tab_method:
    st.download_button("Download working paper (Markdown)", to_markdown(run), file_name="greentrak_working_paper.md",
                       mime="text/markdown")
    st.download_button("Download full data (JSON)", to_json(run), file_name="greentrak_results.json",
                       mime="application/json")
    with st.expander("How the ratings work", expanded=True):
        st.write("Each company is rated on four dimensions. The overall rating is the worst dimension that could be "
                 "rated. Missing evidence is never green, and green needs at least two dimensions to be rated. If an evidence file "
                 "is not loaded, or a name matches several companies, those dimensions are shown as not rated rather than "
                 "as a failure.")
        st.write("- **Target commitment** (SBTi): green for a validated near term target, amber for a commitment only, "
                 "a 2 degree level target, or no record, red if the target has been removed or has expired.")
        st.write(f"- **Climate governance** (TPI Management Quality): green at level {MQ_GREEN_AT} or above, amber at "
                 f"level {MQ_AMBER_AT}, red below that, and not rated if TPI has not assessed the company.")
        st.write("- **Emissions pathway** (TPI Carbon Performance): green if aligned with a 1.5 or below 2 degree "
                 "benchmark, amber for Paris or national pledges or no suitable disclosure, red if not aligned, "
                 "and not rated where there is no benchmark. Benchmarks used: "
                 + ", ".join(CP_LABELS.values()) + ".")
        st.write("- **Evidence coverage**: green if all three sources hold evidence, amber if two do, red if fewer.")
    with st.expander("Limitations", expanded=True):
        for item in LIMITATIONS:
            st.write(f"- {item}")
