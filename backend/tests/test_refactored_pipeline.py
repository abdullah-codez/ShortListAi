import asyncio
import os
import sys
from pathlib import Path

from backend.pipeline import run_pipeline
from backend.schemas.job import JobStatus
from backend.schemas.resume import StretchLevel

SAMPLE_JD = """
Senior Full-Stack & AI Engineer
Company: CloudScale AI
Location: Remote

About the Role:
We are looking for a Senior Software Engineer to design, build, and deploy production-grade LLM applications and scalable microservices.

Responsibilities:
- Architect and deploy scalable backend services in Python (FastAPI) and PostgreSQL.
- Integrate large language models (LLMs) and vector databases for semantic search and retrieval-augmented generation (RAG).
- Containerize applications using Docker and orchestrate on Kubernetes with CI/CD automation.
- Collaborate with frontend engineers to integrate reactive UI components using Next.js and TypeScript.

Mandatory Qualifications:
- 4+ years software engineering experience.
- Strong proficiency in Python, FastAPI, and SQL.
- Hands-on experience deploying LLM applications, RAG pipelines, and prompt engineering.
- Solid understanding of Docker, CI/CD, and cloud infrastructure.

Preferred Qualifications:
- Experience with Kubernetes, Redis, and LangChain/LlamaIndex.
- Familiarity with TypeScript and React.
"""

async def main():
    pdf_path = r"C:\Users\ADVANCE COMPUTERS\.gemini\antigravity\brain\2ebc1eb1-e3be-488a-aa34-9fb62e210ddb\.user_uploaded\media_1794147222322_fde86070.pdf"
    if not os.path.exists(pdf_path):
        print(f"Error: {pdf_path} not found.")
        sys.exit(1)

    with open(pdf_path, "rb") as f:
        file_bytes = f.read()

    job_id = "test_verify_e2e_refactor"
    print(f"--- Starting End-to-End Pipeline Test (Job ID: {job_id}) ---")

    def progress_callback(status: str, progress: int, message: str):
        print(f"[{progress:3d}%] [{status:12s}] {message}")

    job = await run_pipeline(
        job_id=job_id,
        file_bytes=file_bytes,
        filename="sample_resume.pdf",
        jd_text=SAMPLE_JD,
        candidate_context="I have 5 years building Python microservices and fine-tuning AI models.",
        stretch_level=StretchLevel.moderate,
        progress_callback=progress_callback
    )

    print(f"\nPipeline Finished!")
    print(f"Job Status: {job.status}")
    print(f"Error Message: {job.error_message}")
    print(f"Output PDF: {job.output_pdf_path}")
    print(f"Output TeX: {job.output_tex_path}")

    assert job.status == JobStatus.done, f"Expected done, got {job.status}"
    assert job.output_pdf_path and os.path.exists(job.output_pdf_path), "PDF file was not generated!"
    assert job.output_tex_path and os.path.exists(job.output_tex_path), "TeX file was not generated!"

    pdf_size = os.path.getsize(job.output_pdf_path)
    print(f"Generated PDF Size: {pdf_size} bytes")
    assert pdf_size > 1000, "PDF seems too small or corrupt!"

    print("\nSUCCESS: Complete End-to-End Verification Passed!")

if __name__ == "__main__":
    asyncio.run(main())
