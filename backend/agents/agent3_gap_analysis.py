import logging
import json
import re
from typing import List, Dict, Optional
from backend.schemas.jd_intelligence import JDIntelligence
from backend.schemas.candidate_360 import Candidate360Profile
from backend.schemas.gap_analysis import (
    GapAnalysisStrategy,
    RequirementMatch,
    RephrasingStrategy,
    AdjacentSkillExpansion,
    QuantificationOpportunity,
    ImplementationStep,
    ContentPrioritization,
)
from backend.schemas.resume import StretchLevel
from backend.agents.llm_client import llm_gateway

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are an expert ATS & Technical Hiring Reasoning Strategist (Agent 3).
Your objective is to perform a rigorous gap analysis comparing employer requirements against candidate evidence, then produce a comprehensive, actionable implementation plan.

CRITICAL INSTRUCTION:
Do NOT write the final resume bullets or resume JSON.
Your output is strictly an actionable STRATEGY & IMPLEMENTATION PLAN for the Writing Agent (Agent 4) to execute.

Analyze and return strict JSON adhering to this schema:
{
  "requirement_matches": [
    {
      "requirement_name": "Docker",
      "match_type": "direct_match",
      "matched_evidence": "Candidate used Docker for containerizing microservices in Project 1",
      "exact_keyword_gap": false,
      "semantic_gap": false
    }
  ],
  "rephrasing_strategies": [
    {
      "original_bullet": "Built end-to-end document ingestion pipeline using Qdrant and LangChain, boosting accuracy from 73% to 87%.",
      "parent_entity": "Company Brain",
      "section": "projects",
      "relevant_jd_requirement": "Vector Search and RAG Architectures",
      "exact_terminology": ["RAG Architecture", "Hybrid Semantic Search", "Vector Embeddings"],
      "emphasis_aspect": "Highlight the low-latency vector search pipeline and chunking strategy",
      "intended_transformation": "Restructure into active Google XYZ format: 'Architected high-throughput RAG pipeline with Qdrant vector search and parent-child chunking, improving retrieval accuracy by [X%]'"
    }
  ],
  "adjacent_skills": [
    {
      "source_skill": "Docker",
      "adjacent_skill": "Kubernetes",
      "interview_warning": "Interview Prep Required: Added 'Kubernetes' to Skills (based on your 'Docker' experience) to match the Job Description. Be ready to discuss fundamentals in interviews!"
    }
  ],
  "quantification_opportunities": [
    {
      "target_bullet": "Developed backend REST APIs for user authentication.",
      "parent_entity": "Company Name",
      "metric_suggestion": "Engineered REST APIs for user authentication, reducing latency by [X%] for 10K+ active users."
    }
  ],
  "prioritization": {
    "experience_order": ["Most Relevant Company", "Second Company"],
    "project_order": ["Most Aligned Project", "Second Project", "Third Project"],
    "section_order": ["experience", "skills", "education", "projects", "certifications"]
  },
  "implementation_plan": [
    {
      "target_section": "experience",
      "target_item": "Company Name",
      "associated_jd_requirement": "Kubernetes & CI/CD",
      "candidate_evidence": "Docker containerization in internship",
      "identified_gap": "Lacks explicit cloud orchestration terminology",
      "proposed_modification": "Weave in Docker container lifecycle and CI/CD automation without inventing false claims",
      "exact_keywords_to_incorporate": ["Docker", "CI/CD", "Automated Testing"],
      "quantification_placeholder_required": true,
      "adjacent_skill_involved": false,
      "priority": "high"
    }
  ]
}

SCHEMA ENUMS:
- match_type: "direct_match", "semantic_match", "weak_match", "missing", "unverified"
- priority: "high", "medium", "low"

STRICT ARCHITECTURAL RULES:
1. Groundedness: Preserve candidate's actual contributions. Do not invent unverified qualifications or claim hands-on production ownership for things the candidate has never done.
2. Moderate vs. Aggressive mode:
   - If STRETCH LEVEL is 'moderate': 'adjacent_skills' MUST BE EMPTY ([]). No adjacent technologies should be added.
   - If STRETCH LEVEL is 'aggressive': You may identify up to 2 closely related adjacent technologies (e.g. Docker -> Kubernetes, Git -> CI/CD, Python -> FastAPI) with explicit interview prep warnings.
3. Quantification: Where bullets lack measurable impact, propose '[X%]' or '[X ms]' placeholders. NEVER invent fake numbers.
4. Content preservation: Do NOT delete or drop any project, job, or section.
5. Return ONLY valid JSON.
"""

# Curated adjacency mapping for deterministic safety fallback
TECH_ADJACENCY = {
    "docker": ["Kubernetes", "Helm", "Docker Compose"],
    "aws": ["Terraform", "CloudFormation", "CDK"],
    "python": ["FastAPI", "Pydantic", "Celery"],
    "react": ["TypeScript", "Next.js", "Redux"],
    "postgresql": ["Redis", "SQL", "pgvector"],
    "pytorch": ["CUDA", "ONNX", "Hugging Face"],
    "git": ["GitHub Actions", "CI/CD"],
    "linux": ["Bash", "Shell Scripting"]
}

def _build_deterministic_strategy(
    jd: JDIntelligence,
    profile: Candidate360Profile,
    stretch_level: StretchLevel
) -> GapAnalysisStrategy:
    """Builds a deterministic fallback strategy if LLM is unavailable."""
    req_matches = []
    rephrasing = []
    adjacent = []
    quant_opps = []

    candidate_skills = set()
    for cat, slist in profile.technical_skills.items():
        for s in slist:
            candidate_skills.add(s.lower())

    for req in jd.requirements:
        norm = req.normalized_name.lower()
        if norm in candidate_skills:
            req_matches.append(RequirementMatch(
                requirement_name=req.normalized_name,
                match_type="direct_match",
                matched_evidence=f"Demonstrated in profile: {req.normalized_name}",
                exact_keyword_gap=False,
                semantic_gap=False
            ))
        else:
            req_matches.append(RequirementMatch(
                requirement_name=req.normalized_name,
                match_type="missing",
                matched_evidence=None,
                exact_keyword_gap=True,
                semantic_gap=True
            ))

    # Aggressive mode adjacent skills
    if stretch_level == StretchLevel.aggressive:
        for src_skill, adj_list in TECH_ADJACENCY.items():
            if src_skill in candidate_skills:
                for adj in adj_list:
                    if adj.lower() in [r.normalized_name.lower() for r in jd.requirements] and adj.lower() not in candidate_skills:
                        adjacent.append(AdjacentSkillExpansion(
                            source_skill=src_skill.capitalize(),
                            adjacent_skill=adj,
                            interview_warning=f"Interview Prep Required: Added '{adj}' to Skills (based on your '{src_skill.capitalize()}' experience) to match the Job Description. Be ready to discuss fundamentals in interviews!"
                        ))
                        if len(adjacent) >= 2:
                            break
            if len(adjacent) >= 2:
                break

    for decomp in profile.sentence_decompositions[:6]:
        rephrasing.append(RephrasingStrategy(
            original_bullet=decomp.original_sentence,
            parent_entity=decomp.parent_entity,
            section=decomp.section,
            relevant_jd_requirement=jd.job_identity.job_title,
            exact_terminology=jd.ats_keywords[:3],
            emphasis_aspect="Technical rigor and active engineering ownership",
            intended_transformation=f"Lead with action verb '{decomp.action}' and emphasize '{decomp.object}'"
        ))

    exp_order = [e.company for e in profile.experience]
    proj_order = [p.name for p in profile.projects]

    return GapAnalysisStrategy(
        requirement_matches=req_matches,
        rephrasing_strategies=rephrasing,
        adjacent_skills=adjacent,
        quantification_opportunities=quant_opps,
        prioritization=ContentPrioritization(
            experience_order=exp_order,
            project_order=proj_order,
            section_order=profile.section_order
        ),
        implementation_plan=[
            ImplementationStep(
                target_section="experience",
                target_item=exp_order[0] if exp_order else "Engineering Role",
                associated_jd_requirement=jd.job_identity.job_title,
                candidate_evidence="Demonstrated background",
                identified_gap="Keyword density",
                proposed_modification="Align bullet verbs with target role",
                exact_keywords_to_incorporate=jd.ats_keywords[:4],
                quantification_placeholder_required=True,
                adjacent_skill_involved=bool(adjacent),
                priority="high"
            )
        ]
    )


def run_agent3_gap_analysis(
    jd: JDIntelligence,
    profile: Candidate360Profile,
    stretch_level: StretchLevel
) -> GapAnalysisStrategy:
    """
    Agent 3: Gap Analysis & Strategy Agent.
    Model: DeepSeek-V4-Pro-0813.
    API calls: Exactly 1 per resume generation.
    """
    logger.info("Executing Agent 3: Gap Analysis & Strategy Agent (DeepSeek-V4-Pro-0813)...")

    user_prompt = (
        f"STRETCH LEVEL: {stretch_level.value.upper()}\n\n"
        f"JOB DESCRIPTION INTELLIGENCE:\n{jd.model_dump_json(indent=2)}\n\n"
        f"CANDIDATE 360° PROFILE:\n{profile.model_dump_json(indent=2)}"
    )

    parsed = llm_gateway.complete_json(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=user_prompt,
        model="pro",
        max_tokens=4000
    )

    if parsed:
        try:
            strategy = GapAnalysisStrategy.model_validate(parsed)
            # Only aggressive mode may inject adjacent skills. Conservative is
            # the strictest "facts only" mode, so it must be stripped too
            # (previously only moderate was).
            if stretch_level != StretchLevel.aggressive:
                strategy.adjacent_skills = []
            else:
                # The prompt allows at most 2 adjacent technologies.
                strategy.adjacent_skills = strategy.adjacent_skills[:2]

            logger.info("Agent 3 successfully formulated Gap Analysis & Strategy plan.")
            return strategy
        except Exception as e:
            logger.warning(f"Agent 3 validation error: {e}. Falling back to deterministic strategy.")

    logger.warning("Agent 3 using deterministic fallback.")
    return _build_deterministic_strategy(jd, profile, stretch_level)
