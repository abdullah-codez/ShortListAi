export type StretchLevel = 'moderate' | 'aggressive';

/** Error carrying the HTTP status so callers can branch on it reliably. */
export class ApiError extends Error {
  status: number;
  limitReached: boolean;
  constructor(message: string, status: number, limitReached = false) {
    super(message);
    this.status = status;
    this.limitReached = limitReached;
  }
}

/**
 * FastAPI returns `detail` as a string, an object ({message}), or an array of
 * validation errors. Passing a non-string to `new Error()` produced
 * "[object Object]" in the UI.
 */
function extractDetail(data: any, fallback: string): string {
  const detail = data?.detail;
  if (!detail) return fallback;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    return detail.map((d) => d?.msg || JSON.stringify(d)).join('; ') || fallback;
  }
  if (typeof detail === 'object') return detail.message || detail.error || fallback;
  return fallback;
}

export interface SessionStatus {
  session_token: string;
  generation_count: number;
  max_generations: number;
  can_generate: boolean;
  message: string;
}

export interface JobProgress {
  stage: string;
  pct: number;
  message: string;
}

export interface LintReport {
  page_budget_ok: boolean;
  estimated_line_count: number;
  auto_fixed_items: string[];
  weak_verbs_found: string[];
  trailing_periods_fixed: number;
  pronoun_violations_fixed: number;
  canonical_spelling_fixes: string[];
  orphan_line_risks: string[];
  metric_placeholders: string[];
  skills_violations_removed: string[];
  contact_violations_fixed: string[];
  overall_score: number;
}

export interface ContactInfo {
  name: string;
  email: string;
  location?: string | null;
  phone?: string | null;
  github?: string | null;
  linkedin?: string | null;
  portfolio?: string | null;
  work_auth?: string | null;
  clearance?: string | null;
}

export interface EducationEntry {
  institution: string;
  location?: string | null;
  degree: string;
  grad_date?: string | null;
  gpa?: string | null;
  details?: string[];
}

export interface ExperienceEntry {
  company: string;
  location?: string | null;
  title: string;
  date_range: string;
  bullets: string[];
  relevance_score?: number;
  bullet_budget?: number;
}

export interface ProjectEntry {
  name: string;
  technologies: string;
  date_range?: string | null;
  url?: string | null;
  bullets: string[];
  relevance_score?: number;
}

export interface CertificationEntry {
  name: string;
  issuer?: string | null;
  date?: string | null;
}

export interface SkillCategory {
  category_name: string;
  skills: string;
}

export interface SkillsSection {
  languages?: string;
  frameworks?: string;
  tools?: string;
  cloud?: string | null;
  coursework?: string | null;
  categories?: SkillCategory[];
  injected_skills?: string[];
}

export interface ResumeAST {
  contact: ContactInfo;
  education: EducationEntry[];
  experience: ExperienceEntry[];
  projects: ProjectEntry[];
  skills: SkillsSection;
  certifications: CertificationEntry[];
  publications: string[];
  awards: string[];
  leadership: string[];
  custom_sections: Record<string, string[]>;
  summary?: string | null;
  candidate_profile?: string;
  yoe?: number;
  page_budget?: number;
  section_order: string[];
  section_titles?: Record<string, string>;
  metric_placeholders?: string[];
  interview_warnings?: string[];
}

export interface UpdateASTResponse {
  success: boolean;
  job_id: string;
  page_count: number;
  pdf_url: string;
  tex_url: string;
  preview_images: string[];
  error?: string | null;
}

export interface ResumeJob {
  id: string;
  status: string;
  stretch_level: StretchLevel;
  jd_text: string;
  candidate_context: string;
  original_resume_ast?: ResumeAST;
  jd_analysis?: any;
  final_resume_ast?: ResumeAST;
  lint_report?: LintReport;
  page_count?: number;
  interview_warnings: string[];
  metric_placeholders: string[];
  error_message?: string;
}

export async function fetchSessionStatus(): Promise<SessionStatus> {
  const res = await fetch('/api/v1/session/status');
  if (!res.ok) throw new Error('Failed to fetch session status');
  return res.json();
}

export async function createJob(
  file: File,
  jdText: string,
  candidateContext: string,
  stretchLevel: StretchLevel
): Promise<{ job_id: string; session_token: string }> {
  const formData = new FormData();
  formData.append('resume_file', file);
  formData.append('jd_text', jdText);
  formData.append('candidate_context', candidateContext);
  formData.append('stretch_level', stretchLevel);

  const res = await fetch('/api/v1/jobs', {
    method: 'POST',
    body: formData,
  });

  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    if (res.status === 429) {
      // The quota message text does not contain "limit reached", so callers
      // must check `limitReached` rather than matching on the message.
      throw new ApiError(
        extractDetail(errorData, 'Beta generation limit reached'),
        429,
        Boolean(errorData?.detail?.feedback_required ?? true)
      );
    }
    throw new ApiError(extractDetail(errorData, 'Failed to submit resume job'), res.status);
  }

  return res.json();
}

export async function getJob(jobId: string): Promise<ResumeJob> {
  const res = await fetch(`/api/v1/jobs/${jobId}`);
  if (!res.ok) throw new ApiError('Failed to retrieve job details', res.status);
  return res.json();
}

export async function submitFeedback(sessionToken: string, text: string, rating: number, email?: string) {
  const res = await fetch('/api/v1/feedback', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      session_token: sessionToken,
      feedback_text: text,
      rating,
      email: email || null,
    }),
  });
  // Previously a 4xx/5xx was reported to the user as "Feedback Received!".
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new ApiError(extractDetail(data, 'Failed to submit feedback'), res.status);
  return data;
}

export async function updateJobAST(jobId: string, ast: ResumeAST): Promise<UpdateASTResponse> {
  const res = await fetch(`/api/v1/jobs/${jobId}/ast`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ast }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new ApiError(extractDetail(err, 'Failed to update resume AST'), res.status);
  }
  return res.json();
}

