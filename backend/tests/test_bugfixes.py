"""Regression tests for the bugs documented in REPORTFIX.md."""
from backend.schemas.resume import (
    ResumeAST, ContactInfo, EducationEntry, ExperienceEntry, ProjectEntry, SkillsSection,
    SkillCategory, StretchLevel,
)
from backend.schemas.candidate_360 import Candidate360Profile
from backend.schemas.gap_analysis import GapAnalysisStrategy, AdjacentSkillExpansion
from backend.renderer.latex_escaper import escape_latex_str, href_url_str, clean_url_str, escape_ast
from backend.renderer.latex_renderer import renderer
from backend.agents.agent1_parser import fix_broken_ligatures, calculate_yoe, parse_resume_deterministic
from backend.agents.agent1_jd_intelligence import analyze_jd_intelligence_deterministic
from backend.agents.agent5_linter import lint_and_autofix_resume
from backend.agents import agent3_gap_analysis, agent4_resume_writer
from backend.agents.agent4_resume_writer import _build_deterministic_ast_from_profile
from backend.pipeline import reconcile_section_order


def _ast(**kw):
    return ResumeAST(contact=ContactInfo(name="A", email="a@b.co"), **kw)


# --- Renderer / escaping -----------------------------------------------------

def test_backslash_has_no_stray_braces():
    assert escape_latex_str("C:\\x") == r"C:\textbackslash{}x"


def test_href_keeps_tilde_and_encodes_braces():
    href = href_url_str("https://example.com/~jane/a{b}")
    assert "~jane" in href and "textasciitilde" not in href
    assert "%7Bb%7D" in href.replace("\\", "")
    assert clean_url_str("https://www.github.com/johndoe/") == "github.com/johndoe"


def test_blank_section_title_falls_back_to_default():
    ast = _ast(experience=[ExperienceEntry(company="X", title="Y", date_range="2020", bullets=["b"])],
               section_order=["experience"], section_titles={"experience": ""})
    tex = renderer.render_tex(ast)
    assert r"\section{EXPERIENCE}" in tex and r"\section{}" not in tex


def test_missing_email_renders_no_empty_mailto():
    tex = renderer.render_tex(ResumeAST(contact=ContactInfo(name="A", email="")))
    assert "mailto:" not in tex


# --- Parser --------------------------------------------------------------------

def test_ligature_repair_does_not_corrupt_real_text():
    assert fix_broken_ligatures("Languages: C Python Java") == "Languages: C Python Java"
    assert fix_broken_ligatures("John F Kennedy") == "John F Kennedy"
    assert fix_broken_ligatures("Plan B for growth") == "Plan B for growth"
    assert fix_broken_ligatures("V oice AI and T ools") == "Voice AI and Tools"


def _job(d):
    return ExperienceEntry(company="x", title="y", date_range=d)


def test_yoe_uses_months_and_merges_overlaps():
    assert calculate_yoe([_job("Jun 2023 -- Aug 2023")]) == 0
    assert calculate_yoe([_job("Jan 2018 -- Dec 2019"), _job("Jun 2018 -- Dec 2019")]) == 2
    assert calculate_yoe([_job("")]) == 0


def test_parser_never_fabricates():
    ast = parse_resume_deterministic(
        "Jane Doe\njane@hotmail.com\nEXPERIENCE\n- Did a thing\nEDUCATION\nState University, 2019\n"
    )
    assert ast.contact.portfolio is None  # not "hotmail.com"
    assert ast.experience[0].date_range == ""  # not "2022 -- Present"
    assert ast.education[0].degree == ""  # not "Bachelor of Science"
    no_email = parse_resume_deterministic("Jane Doe\nEXPERIENCE\n- x\n")
    assert no_email.contact.email == ""


def test_unknown_heading_becomes_custom_section():
    ast = parse_resume_deterministic(
        "Jane\nEXPERIENCE\nEngineer, Acme\nJan 2020 -- Present\n- Built it\nINTERESTS\nChess\n"
    )
    assert ast.custom_sections.get("Interests") == ["Chess"]
    assert "Chess" not in " ".join(ast.experience[0].bullets)


# --- Linter --------------------------------------------------------------------

def test_linter_handles_missing_grad_date_and_numeric_dates():
    ast = _ast(education=[EducationEntry(institution="U", degree="BS")],
               experience=[ExperienceEntry(company="X", title="Y", date_range="06-2022 - Present", bullets=[])])
    ast, _ = lint_and_autofix_resume(ast)
    assert ast.education[0].grad_date is None
    assert ast.experience[0].date_range == "06-2022 -- Present"


def test_linter_keeps_github_actions_and_io():
    ast = _ast(experience=[ExperienceEntry(company="X", title="Y", date_range="2020", bullets=[
        "Built CI with GitHub Actions", "I/O throughput improved 2x"])],
        skills=SkillsSection(tools="Git, GitHub"))
    ast, report = lint_and_autofix_resume(ast)
    assert ast.experience[0].bullets[0] == "Built CI with GitHub Actions"
    assert report.pronoun_violations_fixed == 0
    assert ast.skills.tools == "Git"


# --- Agents --------------------------------------------------------------------

def test_jd_fallback_matches_cpp_and_ignores_internal():
    jd = analyze_jd_intelligence_deterministic("Engineer\nC++ on internal tools, strong leadership")
    assert "C++" in jd.ats_keywords
    assert jd.job_identity.seniority_level == "mid"


def test_conservative_mode_strips_adjacent_skills(monkeypatch):
    monkeypatch.setattr(agent3_gap_analysis.llm_gateway, "complete_json", lambda **kw: {
        "adjacent_skills": [{"source_skill": "Docker", "adjacent_skill": "Kubernetes", "interview_warning": "w"}]})
    jd = analyze_jd_intelligence_deterministic("Engineer\nDocker")
    profile = Candidate360Profile(contact=ContactInfo(name="A", email="a@b.co"))
    strat = agent3_gap_analysis.run_agent3_gap_analysis(jd, profile, StretchLevel.conservative)
    assert strat.adjacent_skills == []


def test_deterministic_ast_keeps_all_skill_buckets():
    profile = Candidate360Profile(
        contact=ContactInfo(name="A", email="a@b.co"),
        technical_skills={"languages": ["Python"], "libraries": ["LangChain"], "platforms": ["AWS"],
                          "Generative AI": ["RAG"]},
    )
    ast = _build_deterministic_ast_from_profile(profile, GapAnalysisStrategy())
    rendered = " ".join(c.skills for c in ast.skills.categories)
    for skill in ["Python", "LangChain", "AWS", "RAG"]:
        assert skill in rendered


def test_injected_skill_lands_in_rendered_categories(monkeypatch):
    profile = Candidate360Profile(contact=ContactInfo(name="A", email="a@b.co"))
    llm_out = _ast(skills=SkillsSection(categories=[SkillCategory(category_name="Tools", skills="Docker")])).model_dump()
    monkeypatch.setattr(agent4_resume_writer.llm_gateway, "complete_json", lambda **kw: llm_out)
    strategy = GapAnalysisStrategy(adjacent_skills=[
        AdjacentSkillExpansion(source_skill="Docker", adjacent_skill="Kubernetes", interview_warning="w")])
    jd = analyze_jd_intelligence_deterministic("Engineer")
    ast = agent4_resume_writer.run_agent4_resume_writer(jd, profile, strategy)
    assert "Kubernetes" in ast.skills.categories[0].skills


def test_agent4_strips_unapproved_injected_skills(monkeypatch):
    profile = Candidate360Profile(contact=ContactInfo(name="A", email="a@b.co"))
    llm_out = _ast(skills=SkillsSection(
        categories=[SkillCategory(category_name="Tools", skills="Docker, Kubernetes")],
        injected_skills=["Kubernetes"]), interview_warnings=["k8s"]).model_dump()
    monkeypatch.setattr(agent4_resume_writer.llm_gateway, "complete_json", lambda **kw: llm_out)
    jd = analyze_jd_intelligence_deterministic("Engineer")
    ast = agent4_resume_writer.run_agent4_resume_writer(jd, profile, GapAnalysisStrategy())
    assert ast.skills.categories[0].skills == "Docker"
    assert ast.interview_warnings == []


def test_agent4_restores_dropped_middle_job(monkeypatch):
    from backend.schemas.candidate_360 import CandidateExperience
    profile = Candidate360Profile(contact=ContactInfo(name="A", email="a@b.co"), experience=[
        CandidateExperience(company=c, title="Eng", date_range="2020") for c in ["A", "B", "C"]])
    llm_out = _ast(experience=[ExperienceEntry(company=c, title="Eng", date_range="2020") for c in ["C", "A"]]).model_dump()
    monkeypatch.setattr(agent4_resume_writer.llm_gateway, "complete_json", lambda **kw: llm_out)
    jd = analyze_jd_intelligence_deterministic("Engineer")
    ast = agent4_resume_writer.run_agent4_resume_writer(jd, profile, GapAnalysisStrategy())
    assert sorted(e.company for e in ast.experience) == ["A", "B", "C"]


def test_section_order_reconcile_adds_populated_sections():
    ast = _ast(publications=["P"], custom_sections={"Interests": ["Chess"]}, summary="S",
               section_order=["experience"])
    ast = reconcile_section_order(ast)
    assert ast.section_order[0] == "summary"
    assert "publications" in ast.section_order and "Interests" in ast.section_order


# --- DeepSeek gateway / Supabase persistence -----------------------------------

def test_deepseek_tiers_and_thinking_disabled(monkeypatch):
    from types import SimpleNamespace
    from backend.agents.llm_client import LLMGateway
    from backend.config import settings
    gw = LLMGateway.__new__(LLMGateway)
    import threading
    gw._lock, gw._last_call_time = threading.Lock(), 0.0
    sent = {}

    def create(**kw):
        sent.update(kw)
        msg = SimpleNamespace(content='{"ok": true}')
        return SimpleNamespace(choices=[SimpleNamespace(message=msg, finish_reason="stop")])

    gw.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(settings, "DEEPSEEK_THINKING", False)
    assert gw.complete_json("s", "u", model="pro") == {"ok": True}
    assert sent["model"] == settings.DEEPSEEK_PRO_MODEL
    assert sent["extra_body"] == {"thinking": {"type": "disabled"}}
    assert LLMGateway.resolve_model("fast") == settings.DEEPSEEK_FAST_MODEL
    assert LLMGateway.resolve_model(None) == settings.DEEPSEEK_FAST_MODEL


def test_schema_sql_matches_resume_job_and_roundtrips():
    import re
    from pathlib import Path
    from backend.schemas.job import ResumeJob
    from backend.db.supabase_client import DatabaseService
    sql = (Path(__file__).resolve().parents[1] / "db" / "schema.sql").read_text()
    table = re.search(r"create table if not exists public\.resume_jobs \((.*?)\n\);", sql, re.S).group(1)
    columns = {line.split()[0] for line in table.strip().splitlines() if line.strip()}
    assert columns == set(ResumeJob.model_fields)
    job = ResumeJob(id="0b0c9c5e-1111-4222-8333-444455556666", session_token="t",
                    final_resume_ast=_ast(summary="S"), page_count=2)
    back = ResumeJob.model_validate(DatabaseService._job_row(job))
    assert back.session_token == "t" and back.page_count == 2 and back.final_resume_ast.summary == "S"
