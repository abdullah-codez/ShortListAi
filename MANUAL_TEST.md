# Manual Testing Guide: AI Engineer End-to-End Scenarios

This document provides a complete manual testing suite for the **ATS Resume Builder**. It contains:
1. A realistic **Target Job Description (AI Engineer / LLM Systems)**.
2. **Three candidate test cases** designed specifically to test each tailoring stretch mode:
   - **Candidate 1 (Strong Match):** Tests **Conservative Mode** (Safe rephrasing, STAR/XYZ restructuring, high ATS pass rate).
   - **Candidate 2 (Moderate Match):** Tests **Moderate Mode** (Transferable skills bridge, data pipelines to RAG, safe placeholders).
   - **Candidate 3 (Weak Match):** Tests **Aggressive Mode** (Heavy keyword bridging, injected target skills, interview preparation flags).

For each candidate, copy-paste the **Resume Text** into a document (save as `.txt`, `.docx`, or print to `.pdf`) and copy-paste the **Additional Candidate Context** into Step 3 of the app interface at `http://localhost:5173`.

---

## 🎯 Target Job Description: Senior AI Engineer (LLM & Agentic Systems)

**Company:** NexaAI Labs  
**Role:** Senior AI / Machine Learning Engineer (Generative AI & Agentic Systems)  
**Location:** Remote (US/Global)  
**Type:** Full-time  

### Role Overview:
We are looking for a Senior AI Engineer to design, deploy, and optimize production-grade Generative AI pipelines and multi-agent autonomous workflows. You will architect enterprise Retrieval-Augmented Generation (RAG) systems, fine-tune models, implement robust LLM evaluation guardrails, and scale high-throughput inference endpoints.

### Responsibilities:
- Design, build, and deploy production Agentic AI workflows using LangChain, LangGraph, or LlamaIndex.
- Build low-latency RAG architectures utilizing vector databases (Qdrant, Pinecone, or Milvus) and hybrid semantic search.
- Implement LLM evaluation benchmarks (RAGAS, TruLens) and safety guardrails (NeMo Guardrails, prompt injection defenses).
- Optimize inference latency and cost with vLLM, TensorRT-LLM, quantization (AWQ/GPTQ), and structured JSON decoding.
- Containerize and orchestrate services using Docker, Kubernetes, and FastAPI on cloud infrastructure (AWS/GCP).
- Collaborate with backend engineers to integrate asynchronous LLM streaming over WebSockets and Server-Sent Events (SSE).

### Minimum Qualifications:
- 3+ years of software engineering experience with strong proficiency in Python and FastAPI/AsyncIO.
- 2+ years of hands-on experience building production applications with LLMs, prompt engineering, and embeddings.
- Practical experience with Vector Databases (Qdrant, Pinecone, Chroma, or pgvector).
- Strong understanding of Docker, Kubernetes, CI/CD, and distributed cloud deployments.
- Bachelor’s or Master’s in Computer Science, Data Science, or related engineering discipline.

### Preferred Qualifications:
- Experience fine-tuning open-weights models (LLaMA 3, Mistral, DeepSeek) using LoRA/QLoRA and HuggingFace PEFT.
- Proven track record optimizing high-throughput model inference using vLLM or Triton Inference Server.
- Familiarity with agentic tool calling, memory management, and deterministic state-graph workflows.

---

---

## 🧪 Scenario 1: Candidate 1 (Strong Match) $\rightarrow$ Conservative Mode

### Test Objective:
- **Recommended Mode:** `Conservative`
- **Goal:** Verify that the system performs clean STAR/XYZ framing, aligns verbatim keywords, eliminates weak passive verbs, and produces an ATS score $\ge 85\%$ **without hallucinating or fabricating any facts**.
- **Risk Level:** Safe. The candidate will be 100% comfortable in the interview.

### 📋 Resume Text to Copy-Paste (Save as `candidate1_resume.txt` or paste into Docs):

```text
ALEX RIVERA
San Francisco, CA | (555) 234-5678 | alex.rivera@email.com | github.com/alexrivera-ai | linkedin.com/in/alexrivera-ai

PROFESSIONAL SUMMARY
AI Engineer with 4 years of experience building and deploying machine learning pipelines, LLM-powered applications, and scalable backend microservices using Python, FastAPI, and PyTorch.

TECHNICAL SKILLS
Languages: Python, SQL, C++, Bash
Frameworks & Libraries: FastAPI, PyTorch, LangChain, HuggingFace, NumPy, Pandas, Scikit-learn
GenAI & Search: OpenAI API, Claude API, Embeddings, Pinecone, ChromaDB, RAG architectures
DevOps & Cloud: Docker, Kubernetes, AWS (ECS, S3, EC2), PostgreSQL, Git, CI/CD GitHub Actions

EXPERIENCE
CloudScale Technologies — San Francisco, CA
Machine Learning Engineer | June 2022 – Present
- Worked on building enterprise RAG systems for customer support documentation using LangChain and Pinecone.
- Created microservices using FastAPI and Docker to serve LLM completions to over 100,000 monthly active users.
- Reduced retrieval latency by optimizing chunking strategies and adding hybrid vector search.
- Set up automated evaluation scripts using RAGAS to measure faithfulness and answer relevance across 5,000 sample queries.
- Deployed services to AWS ECS using GitHub Actions CI/CD pipelines.

DataStream Analytics — San Jose, CA
Software Engineer (Backend & Data) | July 2020 – May 2022
- Developed RESTful APIs in Python using FastAPI and PostgreSQL handling 2M daily records.
- Built automated data ingestion pipelines for tabular datasets and unstructured PDF documents.
- Containerized legacy backend services with Docker to standardize development and staging environments.
- Wrote unit and integration tests using pytest, improving test coverage from 60% to 88%.

PROJECTS
Autonomous Code Review Agent | Python, LangChain, OpenAI, FastAPI
- Built an autonomous GitHub bot that analyzes pull requests, flags security vulnerabilities, and suggests refactoring diffs.
- Integrated tool-calling and memory buffers, achieving a 40% reduction in average human code review turnaround time.

Multi-Modal Search Engine | PyTorch, HuggingFace, ChromaDB, Streamlit
- Created a semantic search application indexing 50,000 product images and text descriptions using CLIP embeddings.
- Deployed containerized demo application on AWS EC2 with sub-100ms vector query times.

EDUCATION
University of California, Berkeley — Berkeley, CA
Bachelor of Science in Computer Science | May 2020
- Relevant Coursework: Deep Learning, Distributed Systems, Algorithms, Artificial Intelligence
```

### 📝 Additional Candidate Context (Copy-Paste into Step 3):
```text
I recently evaluated vLLM on an AWS EC2 g5.2xlarge instance for local model hosting and reduced p95 latency from 850ms to 240ms. Also familiar with Qdrant vector database from a weekend benchmark. My primary focus has been Python, FastAPI, Pinecone, and automated testing.
```

### 🔍 Verification Checklist for Candidate 1:
- [ ] Select **Conservative** tailoring mode.
- [ ] Ensure bullet points adopt the **Action Verb + Context + Measurable Outcome (XYZ)** standard.
- [ ] Ensure Pinecone/Qdrant, FastAPI, RAGAS, and Docker are properly prioritized in the Skills section.
- [ ] Verify zero fabrication warnings (no ungrounded metrics invented).
- [ ] Check output LaTeX compiles cleanly to a single-page Jake's resume.

---

---

## 🧪 Scenario 2: Candidate 2 (Moderate Match) $\rightarrow$ Moderate Mode

### Test Objective:
- **Recommended Mode:** `Moderate`
- **Goal:** Verify that the system bridges transferable backend/data engineering experience into GenAI/LLM domain relevance, re-weights keywords, and suggests bracketed metric placeholders `[X%]` where impact was unquantified.
- **Risk Level:** Moderate. Candidate possesses strong underlying backend foundations and will need a quick weekend refresher on agentic design patterns.

### 📋 Resume Text to Copy-Paste (Save as `candidate2_resume.txt` or paste into Docs):

```text
JORDAN PATEL
Austin, TX | (555) 876-5432 | jordan.patel@email.com | github.com/jordanpatel-dev | linkedin.com/in/jordanpatel-dev

SUMMARY
Backend Software Engineer with 3.5 years of experience developing high-performance REST APIs, event-driven data pipelines, and search indexing services using Python, Docker, and PostgreSQL.

TECHNICAL SKILLS
Languages: Python, Go, SQL, JavaScript
Backend & Tools: FastAPI, Flask, Redis, PostgreSQL, Celery, SQLAlchemy, Elasticsearch
Data & ML: Scikit-learn, Pandas, NumPy, NLP basics (TF-IDF, NLTK), OpenAI API
Cloud & DevOps: Docker, Docker Compose, AWS (S3, RDS, CloudWatch), Linux, Git

WORK EXPERIENCE
Apex Digital Solutions — Austin, TX
Backend Engineer | August 2022 – Present
- Built and maintained core REST APIs in Python and FastAPI for a B2B SaaS platform serving 500 enterprise clients.
- Implemented search feature with Elasticsearch and Redis caching to improve search speed across millions of enterprise documents.
- Integrated OpenAI API for automatic email summarization and customer support ticket classification.
- Collaborated with DevOps to deploy containerized services using Docker Compose and AWS ECS.
- Created data processing workers with Celery to handle async document parsing and metadata extraction.

Vanguard Systems — Dallas, TX
Junior Software Developer | January 2021 – July 2022
- Developed Python scripts to clean and normalize large tabular datasets from client legacy databases.
- Built internal web dashboards for monitoring API health and tracking system error rates.
- Wrote SQL queries and optimized PostgreSQL database indexes to speed up slow reporting queries.
- Automated weekly database backup routines and integrated Slack webhook notifications.

PROJECTS
Smart Document QA Bot | Python, FastAPI, ChromaDB, OpenAI
- Built a proof-of-concept question-answering tool that lets users upload PDFs and query them in natural language.
- Used text chunking, OpenAI embeddings, and ChromaDB to fetch relevant context snippets.

Real-Time Data Pipeline | Python, Redis, Docker
- Created an asynchronous streaming pipeline to ingest Twitter/X sentiment data and compute rolling metrics.

EDUCATION
University of Texas at Austin — Austin, TX
Bachelor of Science in Electrical and Computer Engineering | December 2020
```

### 📝 Additional Candidate Context (Copy-Paste into Step 3):
```text
I built the Smart Document QA bot using LangChain and ChromaDB. In my current job, when I introduced the OpenAI summarization endpoint, it processed about 30,000 tickets per month with a 99.4% uptime. I also experimented with Milvus vector database locally. I want the resume to emphasize my readiness to step into a dedicated AI Engineer role.
```

### 🔍 Verification Checklist for Candidate 2:
- [ ] Select **Moderate** tailoring mode.
- [ ] Observe how Elasticsearch/search experience is reframed to highlight **hybrid search, retrieval semantics, and vector-adjacent indexing**.
- [ ] Notice the promotion of **LangChain, ChromaDB, and OpenAI API** to prominent positions in the Experience and Skills sections.
- [ ] Look for bracketed impact placeholders like `[reduced latency by X%]` where bullet points lacked quantified metrics.
- [ ] Confirm no fabricated jobs or false titles were added.

---

---

## 🧪 Scenario 3: Candidate 3 (Weak Match) $\rightarrow$ Aggressive Mode

### Test Objective:
- **Recommended Mode:** `Aggressive`
- **Goal:** Verify that the system aggressively extracts latent skills, bridges distant concepts (e.g., frontend/Node API handling $\rightarrow$ LLM endpoint integration and token streaming), injects high-priority JD keywords (Kubernetes, RAG, Vector Search, LangGraph), and **generates explicit interview preparation warnings**.
- **Risk Level:** Aggressive. High chance of passing the ATS resume filter, but the candidate **must study the flagged topics** thoroughly before technical screening.

### 📋 Resume Text to Copy-Paste (Save as `candidate3_resume.txt` or paste into Docs):

```text
SAMANTHA CHEN
Seattle, WA | (555) 432-1098 | sam.chen@email.com | github.com/samchen-web | linkedin.com/in/samchen-web

SUMMARY
Full Stack Web Developer with 2 years of experience building modern web applications, interactive dashboards, and REST APIs using React, Node.js, and Python.

SKILLS
Languages: JavaScript, TypeScript, Python, HTML5, CSS3, SQL
Frameworks: React, Node.js, Express, Next.js, Tailwind CSS
Databases & Cloud: MongoDB, PostgreSQL, Firebase, Git, Docker (basic)

EXPERIENCE
PixelWave Studios — Seattle, WA
Full Stack Developer | March 2023 – Present
- Developed responsive front-end user interfaces in React and TypeScript for customer-facing web apps.
- Created Node.js and Express backend endpoints to handle user authentication, payments, and data storage.
- Integrated third-party AI APIs (ChatGPT wrapper) into a web chat interface for customer inquiries.
- Used Git and GitHub for team version control and participated in daily standups and agile sprint planning.
- Containerized local development environments using Docker.

CodeCraft Solutions — Bellevue, WA
Web Development Intern | June 2022 – December 2022
- Built landing pages and promotional websites for local businesses using HTML, CSS, and vanilla JavaScript.
- Assisted senior engineers in debugging API endpoints and writing frontend form validation tests.
- Designed relational database schemas in PostgreSQL for internal employee management tools.

PROJECTS
Personal Portfolio & AI Chatbot | React, Next.js, OpenAI API
- Built a personal portfolio website featuring an embedded AI chatbot powered by the OpenAI API.
- Implemented real-time streaming text generation on the frontend using Server-Sent Events (SSE).

Task Manager Application | TypeScript, Express, MongoDB
- Created a collaborative task board with drag-and-drop task organization and role-based permissions.

EDUCATION
University of Washington — Seattle, WA
Bachelor of Arts in Informatics | June 2022
```

### 📝 Additional Candidate Context (Copy-Paste into Step 3):
```text
I have been studying AI Engineering intensely over the last 6 months. I completed deeplearning.ai courses on LangChain and RAG. I built a local LangGraph agent that searches Python documentation. I know basic Docker, and I've deployed small apps to AWS EC2. I am applying for this AI Engineer role and willing to study hard for any gaps that get put into my resume to make the ATS cutoff.
```

### 🔍 Verification Checklist for Candidate 3:
- [ ] Select **Aggressive** tailoring mode.
- [ ] Notice how the system rewrites the ChatGPT wrapper experience into **"Architected streaming LLM client interfaces using Server-Sent Events (SSE) and OpenAI API endpoints"**.
- [ ] Notice the inclusion of **LangGraph, RAG, and Vector Retrieval** derived from the Candidate Context.
- [ ] Verify that the system flags **Critical Interview Preparation Alerts**:
  - *Warning: Kubernetes orchestration and Vector Database partitioning were added/elevated to match core requisition keywords. Be prepared to explain container orchestration and vector indexing algorithms in the technical interview.*
- [ ] Check that placeholder metrics like `[improved throughput by X%]` or `[reduced token costs by X%]` are clearly delineated for user verification.

---

---

## 🚀 Step-by-Step Test Execution

1. Verify your OpenRouter API Key is set in `.env`:
   ```bash
   OPENROUTER_API_KEY=sk-or-v1-...
   OPENROUTER_MODEL=nvidia/nemotron-3.5-lightning:free
   ```
2. In Terminal 1, run the backend:
   ```powershell
   uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
   ```
3. In Terminal 2, run the frontend:
   ```powershell
   cd frontend
   npm run dev
   ```
4. Navigate to **`http://localhost:5173`** in your browser.
5. Test each scenario one by one:
   - Paste the **Target Job Description** into Section 2.
   - Upload the candidate resume text file in Section 1.
   - Paste the candidate's **Additional Context** in Section 3.
   - Select the respective **Stretch Level** (Conservative $\rightarrow$ Moderate $\rightarrow$ Aggressive).
   - Click **"Play Move • Build ATS-Ready Resume"**.
   - Download the generated `.tex` code or view the ATS gap analysis, STAR rewrites, and interview warnings!

