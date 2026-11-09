try:
    import pytest
except ImportError:
    pass
from backend.schemas.resume import (
    ResumeAST, ContactInfo, EducationEntry, ExperienceEntry, ProjectEntry, SkillsSection, StretchLevel
)
from backend.schemas.jd import JDAnalysis, RoleLevel
from backend.renderer.latex_escaper import escape_latex_str, clean_url_str, escape_ast
from backend.renderer.page_budget import estimate_total_lines, enforce_page_budget
from backend.agents.agent5_linter import lint_and_autofix_resume
from backend.agents.agent3_strategist import strategize_resume
from backend.renderer.latex_renderer import renderer

def test_latex_escaper():
    raw = "Worked with C++ & Python (100% test coverage) #1 dev_team {core} $50K ARR"
    escaped = escape_latex_str(raw)
    assert r"\&" in escaped
    assert r"\%" in escaped
    assert r"\$" in escaped
    assert r"\#" in escaped
    assert r"\_" in escaped
    assert r"\{core\}" in escaped

def test_clean_url():
    url1 = "https://www.github.com/johndoe/"
    assert clean_url_str(url1) == "github.com/johndoe"
    url2 = "http://myportfolio.dev/"
    assert clean_url_str(url2) == "myportfolio.dev"

def test_deterministic_linter():
    ast = ResumeAST(
        contact=ContactInfo(
            name="John Doe",
            email="john@gmail.com",
            phone="Phone: 123-456-7890",
            github="https://github.com/johndoe"
        ),
        education=[
            EducationEntry(
                institution="State University",
                degree="Bachelor of Science in Computer Science",
                grad_date="Aug. 2020 -- May 2024"
            )
        ],
        experience=[
            ExperienceEntry(
                company="Tech Inc",
                title="Software Engineer",
                date_range="June 2022 -- Current",
                bullets=[
                    "I successfully utilized Docker and Golang to build microservices.",
                    "Helped the team with unit testing."
                ]
            )
        ],
        projects=[
            ProjectEntry(
                name="ChatApp",
                technologies="React.js, HTML/CSS, C/C++",
                bullets=["Built a real-time messaging application."]
            )
        ],
        skills=SkillsSection(
            languages="Python, Golang, C/C++",
            frameworks="React.js, HTML/CSS",
            tools="Git, VS Code, IntelliJ, Team Player, Docker"
        )
    )

    cleaned_ast, report = lint_and_autofix_resume(ast)

    # 1. Contact phone prefix removed
    assert cleaned_ast.contact.phone == "123-456-7890"

    # 2. Date 'Current' normalized to 'Present'
    assert "Present" in cleaned_ast.experience[0].date_range

    # 3. Soft skills and IDEs removed from skills
    assert "VS Code" not in cleaned_ast.skills.tools
    assert "IntelliJ" not in cleaned_ast.skills.tools
    assert "Team Player" not in cleaned_ast.skills.tools
    assert "Docker" in cleaned_ast.skills.tools

    # 4. Canonical spellings enforced
    assert "Go" in cleaned_ast.skills.languages
    assert "C, C++" in cleaned_ast.skills.languages
    assert "HTML, CSS" in cleaned_ast.skills.frameworks
    assert "React" in cleaned_ast.skills.frameworks

    # 5. Trailing periods and pronouns stripped from bullets
    for b in cleaned_ast.experience[0].bullets:
        assert not b.endswith(".")
        assert not b.startswith("I ")
        assert "successfully" not in b.lower()

    assert report.trailing_periods_fixed >= 1
    assert report.pronoun_violations_fixed >= 1

def test_aggressive_adjacency_injection():
    ast = ResumeAST(
        contact=ContactInfo(name="Jane Doe", email="jane@gmail.com"),
        education=[],
        experience=[
            ExperienceEntry(
                company="Cloud Corp",
                title="DevOps Engineer",
                date_range="2022 -- Present",
                bullets=["Containerized services using Docker."]
            )
        ],
        skills=SkillsSection(languages="Python", frameworks="Docker", tools="Git")
    )
    jd = JDAnalysis(
        role_title="Senior Cloud Engineer",
        required_skills=["Kubernetes", "AWS"],
        ats_keywords=["Kubernetes", "AWS", "Docker"]
    )

    aggressive_ast = strategize_resume(ast, jd, StretchLevel.aggressive)
    # Should inject Kubernetes and generate interview warning
    assert "Kubernetes" in aggressive_ast.skills.tools
    assert len(aggressive_ast.interview_warnings) > 0
    assert "Kubernetes" in aggressive_ast.interview_warnings[0]

def test_deterministic_parser_stitching_and_certifications():
    from backend.agents.agent1_parser import parse_resume_deterministic
    sample_text = """
    Jane Developer
    San Francisco, CA | jane@example.com | 123-456-7890 | github.com/janedev | linkedin.com/in/janedev

    EDUCATION
    UC Berkeley
    Bachelor of Science in Computer Science | 2024

    TECHNICAL SKILLS
    • Programming: Python, Go, SQL
    • Machine Learning: PyTorch, RAG, LangChain

    EXPERIENCE
    TechCorp Inc. June 2022 – Present
    Senior Software Engineer San Francisco, CA
    • Developed a distributed caching layer using Redis and Go to index
    and retrieve documents from multiple data clusters.
    • Improved throughput from 500 RPS to 2500 RPS by optimizing
    connection pooling.

    PROJECTS
    SearchEngine | Python, Elasticsearch | 2023
    • Built full-text search indexing 100k articles with semantic
    ranking algorithms.

    CERTIFICATIONS
    • AWS Certified Solutions Architect (AWS)
    """
    ast = parse_resume_deterministic(sample_text)
    assert ast.contact.name == "Jane Developer"
    assert ast.contact.location == "San Francisco, CA"
    assert len(ast.experience) == 1
    assert ast.experience[0].company == "TechCorp Inc."
    assert len(ast.experience[0].bullets) == 2
    assert "and retrieve documents from multiple data clusters" in ast.experience[0].bullets[0]
    assert len(ast.projects) == 1
    assert len(ast.certifications) == 1
    assert ast.certifications[0].name == "AWS Certified Solutions Architect"
    assert ast.certifications[0].issuer == "AWS"

def test_project_heading_link():
    ast = ResumeAST(
        contact=ContactInfo(name="Jane Developer", email="jane@example.com"),
        projects=[
            ProjectEntry(
                name="Company Brain",
                technologies="Python, LangChain",
                url="github.com",
                bullets=["Built end-to-end RAG platform."]
            ),
            ProjectEntry(
                name="Offline Tool",
                technologies="C++",
                url=None,
                bullets=["Optimized binary size."]
            )
        ],
        skills=SkillsSection()
    )
    tex = renderer.render_tex(ast)
    assert r"\href{https://github.com}{\textbf{Company Brain}}" in tex
    assert r"\textbf{Offline Tool}" in tex

    tex_path, pdf_path, err = renderer.compile_pdf("test_proj_link", ast)
    assert err is None
    assert pdf_path is not None

def test_skills_categories_preservation_and_rendering():
    # 1. Test when only legacy fields are passed: linter populates categories
    ast = ResumeAST(
        contact=ContactInfo(name="Jane Developer", email="jane@example.com"),
        skills=SkillsSection(
            languages="Python, SQL, C++, JavaScript",
            frameworks="FastAPI, React",
            tools="Docker, Git",
            cloud="AWS, GCP"
        )
    )
    cleaned_ast, report = lint_and_autofix_resume(ast)
    assert len(cleaned_ast.skills.categories) == 4
    cat_names = [c.category_name for c in cleaned_ast.skills.categories]
    assert "Languages" in cat_names
    assert "Frameworks & Libraries" in cat_names
    assert "Developer Tools" in cat_names
    assert "Cloud & Infrastructure" in cat_names

    # 2. Test when user adds a 5th category: all 5 are rendered without vanishing
    from backend.schemas.resume import SkillCategory
    cleaned_ast.skills.categories.append(SkillCategory(
        category_name="Specialized Skills",
        skills="PyTorch, Hugging Face"
    ))
    tex = renderer.render_tex(cleaned_ast)
    assert r"\textbf{Languages}: Python, SQL, C++, JavaScript" in tex
    assert r"\textbf{Frameworks \& Libraries}: FastAPI, React" in tex
    assert r"\textbf{Developer Tools}: Docker, Git" in tex
    assert r"\textbf{Cloud \& Infrastructure}: AWS, GCP" in tex
    assert r"\textbf{Specialized Skills}: PyTorch, Hugging Face" in tex

    # 3. Test compilation
    tex_path, pdf_path, err = renderer.compile_pdf("test_skills_cat", cleaned_ast)
    assert err is None
    assert pdf_path is not None

if __name__ == "__main__":
    test_latex_escaper()
    test_clean_url()
    test_deterministic_linter()
    test_deterministic_parser_stitching_and_certifications()
    test_project_heading_link()
    test_skills_categories_preservation_and_rendering()
    print("All component tests passed successfully!")

