import React, { useState, useEffect, useRef } from 'react';
import {
  ResumeJob,
  ResumeAST,
  updateJobAST
} from '../../lib/api';
import { ResumeEditor } from './ResumeEditor';
import { ResumePreview } from './ResumePreview';
import {
  Columns,
  Edit3,
  Eye,
  Sparkles,
  Target,
  X
} from 'lucide-react';

interface StepResultProps {
  job: ResumeJob;
  onNewResume: () => void;
}

const defaultEmptyAST: ResumeAST = {
  contact: {
    name: 'Your Name',
    email: 'your.email@example.com',
    location: 'City, ST',
    phone: '',
    github: '',
    linkedin: '',
    portfolio: '',
    work_auth: '',
  },
  education: [],
  experience: [],
  projects: [],
  skills: {
    languages: '',
    frameworks: '',
    tools: '',
    categories: [],
  },
  certifications: [],
  publications: [],
  awards: [],
  leadership: [],
  custom_sections: {},
  section_order: ['experience', 'skills', 'education', 'projects', 'certifications'],
  section_titles: {},
};

export const StepResult: React.FC<StepResultProps> = ({ job, onNewResume }) => {
  // Initialize AST from final_resume_ast or original_resume_ast
  const initialAST: ResumeAST = job.final_resume_ast || job.original_resume_ast || defaultEmptyAST;
  const [ast, setAst] = useState<ResumeAST>(initialAST);

  // Studio and Compilation State
  const [pdfUrl, setPdfUrl] = useState<string>(`/api/v1/jobs/${job.id}/download/pdf`);
  const [texUrl, setTexUrl] = useState<string>(`/api/v1/jobs/${job.id}/download/tex`);
  // Show every page of the initial PDF (previously only page 1 was shown
  // until the first edit, even for a 2-page resume).
  const initialPages = Math.max(1, job.page_count || 1);
  const [previewImages, setPreviewImages] = useState<string[]>(
    Array.from({ length: initialPages }, (_, i) => `/api/v1/jobs/${job.id}/preview/page/${i + 1}`)
  );
  const [pageCount, setPageCount] = useState<number>(initialPages);
  const [isCompiling, setIsCompiling] = useState<boolean>(false);
  const [hasUnsavedChanges, setHasUnsavedChanges] = useState<boolean>(false);
  const [compileError, setCompileError] = useState<string | null>(null);
  const [autoRender, setAutoRender] = useState<boolean>(true);
  const [layoutMode, setLayoutMode] = useState<'split' | 'editor' | 'preview'>('split');
  const [showWarnings, setShowWarnings] = useState<boolean>(true);

  // Debounce compilation timer
  const debounceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  // Monotonic ids so that an older, slower compile response can never
  // overwrite the preview of a newer one, and "Edits Pending" is only
  // cleared when the *latest* edit has been compiled.
  const compileSeqRef = useRef(0);
  const editSeqRef = useRef(0);

  // Compile AST helper
  const executeCompile = async (currentAst: ResumeAST) => {
    const seq = ++compileSeqRef.current;
    const editSeqAtStart = editSeqRef.current;
    setIsCompiling(true);
    setCompileError(null);
    try {
      const res = await updateJobAST(job.id, currentAst);
      if (seq !== compileSeqRef.current) return; // superseded by a newer compile
      if (res.success) {
        setPdfUrl(res.pdf_url);
        setTexUrl(res.tex_url);
        // Always replace the list: an empty list means the compile produced
        // no PDF, and keeping old page URLs would show a stale preview.
        setPreviewImages(res.preview_images || []);
        setPageCount(res.page_count || 1);
        setCompileError(res.error || null);
        if (editSeqRef.current === editSeqAtStart) setHasUnsavedChanges(false);
      }
    } catch (err: any) {
      if (seq !== compileSeqRef.current) return;
      console.error('Compilation failed', err);
      setCompileError(err.message || 'LaTeX compilation error');
    } finally {
      if (seq === compileSeqRef.current) setIsCompiling(false);
    }
  };

  // AST change handler
  const handleASTChange = (updatedAst: ResumeAST) => {
    editSeqRef.current++;
    setAst(updatedAst);
    setHasUnsavedChanges(true);

    if (autoRender) {
      if (debounceTimerRef.current) {
        clearTimeout(debounceTimerRef.current);
      }
      debounceTimerRef.current = setTimeout(() => {
        executeCompile(updatedAst);
      }, 1000);
    }
  };

  // Manual Recompile
  const handleManualRecompile = () => {
    if (debounceTimerRef.current) {
      clearTimeout(debounceTimerRef.current);
    }
    executeCompile(ast);
  };

  // Cleanup debounce on unmount
  useEffect(() => {
    return () => {
      if (debounceTimerRef.current) {
        clearTimeout(debounceTimerRef.current);
      }
    };
  }, []);

  // Match the backend default (LintReport.overall_score = 100).
  const score = job.lint_report?.overall_score ?? 100;

  return (
    <div className="space-y-4 w-full">
      {/* Top Banner: Score, Status, Layout Mode & Action Controls */}
      <div className="chess-panel p-4 flex flex-col md:flex-row items-center justify-between gap-4 border-2 border-[#383632]">
        <div className="flex items-center space-x-3.5 w-full md:w-auto">
          <div className="flex flex-col items-center justify-center w-14 h-14 rounded-xl bg-[#21201d] border-2 border-[#81b64c] text-[#81b64c] shadow-[0_3px_0_#537b2b] flex-shrink-0">
            <span className="text-xl font-black">{Math.round(score)}</span>
            <span className="text-[8px] font-black uppercase text-[#9e9c97] tracking-wider">ATS Score</span>
          </div>

          <div>
            <div className="flex items-center space-x-2">
              <h2 className="text-base sm:text-lg font-black text-white uppercase tracking-tight">
                Resume Studio & Live Editor
              </h2>
              <span className="text-[10px] bg-[#1d2616] text-[#81b64c] border border-[#81b64c]/40 px-2 py-0.5 rounded font-black uppercase hidden sm:inline-block">
                Interactive Mode
              </span>
            </div>
            <p className="text-[11px] text-[#9e9c97] mt-0.5 font-medium">
              Edit any field on the left; preview renders live on the right. Add or reorder sections with arrows.
            </p>
          </div>
        </div>

        {/* View Switcher & Action Buttons */}
        <div className="flex flex-wrap items-center gap-2 justify-end w-full md:w-auto">
          {/* Layout Mode Selector */}
          <div className="flex items-center bg-[#21201d] p-1 rounded-lg border border-[#383632]">
            <button
              type="button"
              onClick={() => setLayoutMode('split')}
              className={`flex items-center space-x-1 px-2.5 py-1 text-xs font-bold uppercase rounded transition ${
                layoutMode === 'split'
                  ? 'bg-[#3b3834] text-white shadow-sm'
                  : 'text-[#9e9c97] hover:text-white'
              }`}
              title="Side-by-side split screen"
            >
              <Columns className="w-3.5 h-3.5 text-[#81b64c]" />
              <span className="hidden sm:inline">Split</span>
            </button>
            <button
              type="button"
              onClick={() => setLayoutMode('editor')}
              className={`flex items-center space-x-1 px-2.5 py-1 text-xs font-bold uppercase rounded transition ${
                layoutMode === 'editor'
                  ? 'bg-[#3b3834] text-white shadow-sm'
                  : 'text-[#9e9c97] hover:text-white'
              }`}
              title="Form editor only"
            >
              <Edit3 className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">Editor</span>
            </button>
            <button
              type="button"
              onClick={() => setLayoutMode('preview')}
              className={`flex items-center space-x-1 px-2.5 py-1 text-xs font-bold uppercase rounded transition ${
                layoutMode === 'preview'
                  ? 'bg-[#3b3834] text-white shadow-sm'
                  : 'text-[#9e9c97] hover:text-white'
              }`}
              title="Live PDF preview only"
            >
              <Eye className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">Preview</span>
            </button>
          </div>

          {/* New Resume Button */}
          <button
            type="button"
            onClick={onNewResume}
            className="btn-chess-dark px-3 py-1.5 text-xs font-bold uppercase space-x-1"
          >
            <span>+ New</span>
          </button>
        </div>
      </div>

      {/* Strategic Insights & Priority Action Items (Collapsible Banner) */}
      {showWarnings &&
        ((job.interview_warnings && job.interview_warnings.length > 0) ||
          (job.metric_placeholders && job.metric_placeholders.length > 0)) && (
          <div className="chess-panel p-4 md:p-5 border-2 border-[#383632] border-l-4 border-l-[#ca3431] space-y-3.5 shadow-[0_4px_0_#141311] relative">
            {/* Header Row */}
            <div className="flex items-center justify-between gap-3 border-b border-[#383632] pb-3">
              <div className="flex items-center space-x-2.5">
                <div className="w-7 h-7 rounded-lg bg-[#241414] border border-[#ca3431]/40 text-[#fa412d] flex items-center justify-center flex-shrink-0 shadow-sm">
                  <Sparkles className="w-4 h-4 fill-current/20" />
                </div>
                <div>
                  <h3 className="text-sm font-black text-white uppercase tracking-wider flex items-center gap-2">
                    <span>Tailoring <span className="text-[#fa412d]">Insights</span> & Action Items</span>
                    <span className="text-[10px] bg-[#241414] text-[#fa412d] border border-[#ca3431]/40 px-2 py-0.5 rounded font-black uppercase hidden sm:inline-block">
                      Action Required
                    </span>
                  </h3>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setShowWarnings(false)}
                className="btn-chess-dark px-2.5 py-1 text-xs font-bold uppercase space-x-1 text-[#c3c1be] hover:text-white"
              >
                <X className="w-3.5 h-3.5" />
                <span>Dismiss</span>
              </button>
            </div>

            {/* Injected Skills for Interview Prep */}
            {job.interview_warnings && job.interview_warnings.length > 0 && (
              <div className="space-y-2">
                <div className="flex items-center space-x-2 text-xs font-black text-white uppercase tracking-wide">
                  <Target className="w-3.5 h-3.5 text-[#fa412d]" />
                  <span>Strategic Skill Alignment (Review for Interviews)</span>
                </div>
                <div className="space-y-1.5">
                  {job.interview_warnings.map((w, i) => {
                    const clean = w
                      .replace(/^⚠️\s*/, '')
                      .replace(/^Interview Prep Required:\s*/i, '')
                      .replace(/\bwarning(s)?\b/gi, 'advisory');
                    return (
                      <div
                        key={i}
                        className="bg-[#21201d] border border-[#383632] rounded-lg p-3 text-xs flex items-start gap-3 shadow-[0_2px_0_#141311]"
                      >
                        <span className="text-[10px] font-black uppercase bg-[#241414] text-[#fa412d] border border-[#ca3431]/40 px-2 py-0.5 rounded flex-shrink-0 mt-0.5">
                          Interview Prep
                        </span>
                        <p className="text-xs text-[#e5e3df] leading-relaxed font-medium">
                          {clean}
                        </p>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Metric Placeholders Prompt */}
            {job.metric_placeholders && job.metric_placeholders.length > 0 && (
              <div className="bg-[#21201d] border border-[#383632] rounded-lg p-3 text-xs flex flex-col sm:flex-row sm:items-center justify-between gap-3 shadow-[0_2px_0_#141311]">
                <div className="flex items-center gap-2.5">
                  <span className="font-mono font-black text-[#fa412d] bg-[#241414] border border-[#ca3431]/40 px-2 py-0.5 rounded text-xs shadow-inner flex-shrink-0">
                    [X%]
                  </span>
                  <p className="text-xs text-[#e5e3df] font-medium leading-relaxed">
                    Check bullets with <code className="text-[#fa412d] font-mono font-bold bg-[#1b1a17] px-1 py-0.5 rounded border border-[#383632]">[X%]</code> placeholders in the editor below to fill in your real impact metrics.
                  </p>
                </div>
                <span className="text-[10px] font-black uppercase tracking-wider text-[#9e9c97] bg-[#1b1a17] px-2.5 py-1 rounded border border-[#383632] self-start sm:self-auto flex-shrink-0">
                  Fill In Real Metrics
                </span>
              </div>
            )}
          </div>
        )}

      {/* Studio Area: Split Screen, Editor Focus, or Preview Focus */}
      <div
        className={
          layoutMode === 'split'
            ? 'grid grid-cols-1 lg:grid-cols-2 gap-5 items-start'
            : 'w-full'
        }
      >
        {/* Left Side: Form Editor */}
        {(layoutMode === 'split' || layoutMode === 'editor') && (
          <div className="space-y-4">
            <ResumeEditor
              ast={ast}
              onChange={handleASTChange}
              onRecompile={handleManualRecompile}
              isCompiling={isCompiling}
            />
          </div>
        )}

        {/* Right Side: Sticky Live Preview with Independent Scrollbar */}
        {(layoutMode === 'split' || layoutMode === 'preview') && (
          <div
            className={
              layoutMode === 'split'
                ? 'lg:sticky lg:top-18 lg:h-[calc(100vh-5.5rem)] flex flex-col min-h-0'
                : 'w-full h-[calc(100vh-10rem)] flex flex-col min-h-0'
            }
          >
            <ResumePreview
              jobId={job.id}
              pdfUrl={pdfUrl}
              texUrl={texUrl}
              previewImages={previewImages}
              isCompiling={isCompiling}
              hasUnsavedChanges={hasUnsavedChanges}
              compileError={compileError}
              pageCount={pageCount}
              onRecompile={handleManualRecompile}
              autoRender={autoRender}
              onToggleAutoRender={(enabled) => {
                setAutoRender(enabled);
                // Re-enabling auto-render should flush edits made while it was off.
                if (enabled && hasUnsavedChanges) handleManualRecompile();
              }}
            />
          </div>
        )}
      </div>
    </div>
  );
};
