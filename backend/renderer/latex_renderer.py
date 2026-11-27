import os
import shutil
import platform
import subprocess
import logging
import urllib.request
import tarfile
import io
import threading
from collections import defaultdict
from pathlib import Path
from typing import Tuple, Optional
from jinja2 import Environment, FileSystemLoader

from backend.config import settings
from backend.schemas.resume import ResumeAST
from backend.renderer.latex_escaper import escape_ast, build_link_targets

logger = logging.getLogger(__name__)

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
BACKEND_DIR = Path(__file__).resolve().parent.parent
BIN_DIR = BACKEND_DIR / "bin"


def _ensure_tectonic_binary() -> Optional[Path]:
    """
    Ensures a local standalone Tectonic compiler binary is available in backend/bin/.
    If not already present and on Windows x64, downloads it automatically from CDN.
    """
    is_windows = platform.system() == "Windows"
    binary_name = "tectonic.exe" if is_windows else "tectonic"
    local_bin = BIN_DIR / binary_name

    if local_bin.exists() and os.access(local_bin, os.X_OK):
        return local_bin

    # Check system PATH
    system_tectonic = shutil.which("tectonic")
    if system_tectonic:
        return Path(system_tectonic)

    # Automated download for Windows x64 from high-speed npm CDN tarball
    if is_windows and platform.machine().lower() in ["amd64", "x86_64"]:
        try:
            BIN_DIR.mkdir(parents=True, exist_ok=True)
            logger.info("Standalone LaTeX compiler (Tectonic) not found locally. Auto-fetching from CDN...")
            url = "https://registry.npmjs.org/node-tectonic-windows-x64/-/node-tectonic-windows-x64-1.1.0.tgz"
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read()

            with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
                for member in tar.getmembers():
                    if member.name.endswith("tectonic.exe"):
                        extracted_file = tar.extractfile(member)
                        if extracted_file:
                            with open(local_bin, "wb") as dst:
                                dst.write(extracted_file.read())
                            logger.info(f"Successfully embedded Tectonic compiler to {local_bin}")
                            return local_bin
        except Exception as e:
            logger.warning(f"Could not auto-download Tectonic binary: {e}")

    return None


class LatexRenderer:
    def __init__(self):
        self.env = Environment(
            loader=FileSystemLoader(str(TEMPLATES_DIR)),
            autoescape=False,
            trim_blocks=True,
            lstrip_blocks=True,
            comment_start_string='{##',
            comment_end_string='##}'
        )
        self.template_name = "resume.tex.j2"
        # Serialize compiles per job: concurrent recompiles of the same job
        # write the same resume.tex/resume.pdf and would corrupt each other.
        self._job_locks: dict = defaultdict(threading.Lock)
        self._locks_guard = threading.Lock()

    def _lock_for(self, job_id: str) -> threading.Lock:
        with self._locks_guard:
            return self._job_locks[job_id]

    def render_tex(self, ast: ResumeAST) -> str:
        """Renders escaped ResumeAST into clean LaTeX code."""
        escaped_ast = escape_ast(ast)
        template = self.env.get_template(self.template_name)
        return template.render(
            contact=escaped_ast.contact,
            education=escaped_ast.education,
            experience=escaped_ast.experience,
            projects=escaped_ast.projects,
            skills=escaped_ast.skills,
            certifications=escaped_ast.certifications,
            publications=escaped_ast.publications,
            awards=escaped_ast.awards,
            leadership=escaped_ast.leadership,
            custom_sections=escaped_ast.custom_sections,
            summary=escaped_ast.summary,
            section_order=escaped_ast.section_order,
            section_titles=escaped_ast.section_titles,
            links=build_link_targets(ast),
        )

    def compile_pdf(self, job_id: str, ast: ResumeAST) -> Tuple[str, Optional[str], Optional[str]]:
        """
        Renders LaTeX and compiles it to PDF using an on-premise engine:
        1. Tectonic (standalone Rust/XeTeX binary with on-the-fly package resolution) - Primary
        2. pdflatex (system TeXLive / MiKTeX if installed) - Secondary
        Returns:
            (tex_file_path, pdf_file_path, error_message)
        """
        with self._lock_for(job_id):
            return self._compile_pdf_locked(job_id, ast)

    def _compile_pdf_locked(self, job_id: str, ast: ResumeAST) -> Tuple[str, Optional[str], Optional[str]]:
        tex_content = self.render_tex(ast)

        job_dir = settings.OUTPUT_DIR / job_id
        job_dir.mkdir(parents=True, exist_ok=True)

        tex_path = job_dir / "resume.tex"
        pdf_path = job_dir / "resume.pdf"

        # Save .tex file
        with open(tex_path, "w", encoding="utf-8") as f:
            f.write(tex_content)
        logger.info(f"Generated LaTeX at {tex_path}")

        # Clean up any pre-existing PDF and page previews to guarantee we never
        # return a stale artifact (e.g. an old page_2.png after the resume
        # shrinks to one page, or the previous PDF after a failed compile).
        for stale in [pdf_path, *job_dir.glob("page_*.png")]:
            try:
                stale.unlink()
            except Exception:
                pass

        # Strategy 1: Check for Tectonic standalone compiler
        tectonic_err: Optional[str] = None
        tectonic_bin = _ensure_tectonic_binary()
        if tectonic_bin and tectonic_bin.exists():
            try:
                logger.info(f"Compiling PDF on-prem using Tectonic ({tectonic_bin})...")
                result = subprocess.run(
                    [
                        str(tectonic_bin.resolve()),
                        str(tex_path.resolve()),
                        "--outdir",
                        str(job_dir.resolve()),
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=45,
                )
                if pdf_path.exists():
                    logger.info(f"Successfully compiled PDF via Tectonic at {pdf_path}")
                    return str(tex_path), str(pdf_path), None
                else:
                    err_msg = result.stderr.decode("utf-8", errors="ignore")
                    tectonic_err = err_msg or "Tectonic produced no PDF"
                    logger.warning(f"Tectonic compile issue: {err_msg[:300]}. Falling back to pdflatex...")
            except Exception as e:
                tectonic_err = str(e)
                logger.warning(f"Tectonic execution failed: {e}. Falling back to pdflatex...")

        # Strategy 2: Check for system pdflatex
        pdflatex_bin = shutil.which("pdflatex")
        if pdflatex_bin:
            try:
                logger.info("Compiling PDF using system pdflatex...")
                for _ in range(2):
                    result = subprocess.run(
                        [
                            pdflatex_bin,
                            "-interaction=nonstopmode",
                            f"-output-directory={job_dir}",
                            str(tex_path),
                        ],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        timeout=35,
                    )
                if pdf_path.exists():
                    logger.info(f"Successfully compiled PDF via pdflatex at {pdf_path}")
                    for ext in [".aux", ".log", ".out"]:
                        aux_file = job_dir / f"resume{ext}"
                        if aux_file.exists():
                            aux_file.unlink(missing_ok=True)
                    return str(tex_path), str(pdf_path), None
                else:
                    log_content = result.stdout.decode("utf-8", errors="ignore")
                    return str(tex_path), None, f"LaTeX compilation error: {log_content[-300:]}"
            except Exception as e:
                logger.error(f"Exception during pdflatex compilation: {e}")
                return str(tex_path), None, str(e)

        if tectonic_err:
            # Tectonic exists but failed and there is no pdflatex to fall back
            # to: report the real compile error instead of claiming that no
            # compiler is installed.
            return str(tex_path), None, f"LaTeX compilation error: {tectonic_err[-300:]}"
        logger.warning("No LaTeX compiler found. Returning .tex source only.")
        return str(tex_path), None, "No local LaTeX compiler found. Download .tex to compile."


renderer = LatexRenderer()
