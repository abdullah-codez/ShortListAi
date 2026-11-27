import React, { useState } from 'react';
import {
  Download,
  FileText,
  RefreshCw,
  Check,
  AlertTriangle,
  ZoomIn,
  ZoomOut
} from 'lucide-react';

interface ResumePreviewProps {
  jobId: string;
  pdfUrl: string;
  texUrl: string;
  previewImages: string[];
  isCompiling: boolean;
  hasUnsavedChanges: boolean;
  compileError?: string | null;
  pageCount: number;
  onRecompile: () => void;
  autoRender: boolean;
  onToggleAutoRender: (enabled: boolean) => void;
}

export const ResumePreview: React.FC<ResumePreviewProps> = ({
  jobId,
  pdfUrl,
  texUrl,
  previewImages,
  isCompiling,
  hasUnsavedChanges,
  compileError,
  pageCount,
  onRecompile,
  autoRender,
  onToggleAutoRender,
}) => {
  const [zoom, setZoom] = useState<number>(100);

  const handleZoomIn = () => setZoom((prev) => Math.min(160, prev + 15));
  const handleZoomOut = () => setZoom((prev) => Math.max(60, prev - 15));
  const handleZoomReset = () => setZoom(100);

  // An empty list means the last compile produced no PDF; show a notice
  // instead of requesting a page image that does not exist.
  const pages = previewImages || [];

  return (
    <div className="flex flex-col h-full min-h-0 space-y-3">
      {/* Top Preview Control Bar */}
      <div className="chess-panel p-3 flex flex-wrap items-center justify-between gap-2.5 border border-[#383632] flex-shrink-0">
        {/* Status Badge & Auto-Render */}
        <div className="flex items-center space-x-2">
          {isCompiling ? (
            <div className="flex items-center space-x-1.5 px-2.5 py-1 rounded-lg bg-[#182338] border border-[#2c4370] text-[#6b9bff] text-[11px] font-black uppercase tracking-wider">
              <RefreshCw className="w-3.5 h-3.5 animate-spin" />
              <span>Compiling...</span>
            </div>
          ) : hasUnsavedChanges ? (
            <div className="flex items-center space-x-1.5 px-2.5 py-1 rounded-lg bg-[#292013] border border-[#e6912c] text-[#f59e38] text-[11px] font-black uppercase tracking-wider">
              <span className="w-2 h-2 rounded-full bg-[#f59e38] animate-ping" />
              <span>Edits Pending</span>
            </div>
          ) : (
            <div className="flex items-center space-x-1.5 px-2.5 py-1 rounded-lg bg-[#1d2616] border border-[#81b64c]/40 text-[#81b64c] text-[11px] font-black uppercase tracking-wider">
              <Check className="w-3.5 h-3.5 stroke-[3]" />
              <span>Live Ready ({pageCount} {pageCount === 1 ? 'Page' : 'Pages'})</span>
            </div>
          )}

          {/* Auto Compile Toggle */}
          <label className="hidden sm:flex items-center space-x-1.5 text-[11px] text-[#9e9c97] cursor-pointer hover:text-white select-none pl-1">
            <input
              type="checkbox"
              checked={autoRender}
              onChange={(e) => onToggleAutoRender(e.target.checked)}
              className="rounded bg-[#161513] border-[#383632] text-[#81b64c] focus:ring-0 focus:ring-offset-0 cursor-pointer"
            />
            <span>Auto-Render</span>
          </label>
        </div>

        {/* Action Controls */}
        <div className="flex items-center space-x-2">
          {/* Zoom Controls */}
          <div className="hidden md:flex items-center space-x-1 bg-[#1b1a17] px-1.5 py-0.5 rounded-lg border border-[#383632] text-xs">
            <button
              type="button"
              onClick={handleZoomOut}
              className="p-1 text-[#9e9c97] hover:text-white transition disabled:opacity-30"
              title="Zoom Out"
              disabled={zoom <= 60}
            >
              <ZoomOut className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={handleZoomReset}
              className="px-1.5 py-0.5 text-[10px] font-mono text-[#c3c1be] hover:text-[#81b64c] transition"
              title="Reset Zoom to 100%"
            >
              {zoom}%
            </button>
            <button
              type="button"
              onClick={handleZoomIn}
              className="p-1 text-[#9e9c97] hover:text-white transition disabled:opacity-30"
              title="Zoom In"
              disabled={zoom >= 160}
            >
              <ZoomIn className="w-3.5 h-3.5" />
            </button>
          </div>

          {/* Manual Recompile Button */}
          <button
            type="button"
            disabled={isCompiling}
            onClick={onRecompile}
            className="btn-chess-dark px-3 py-1.5 text-xs font-black uppercase space-x-1"
            title="Re-render resume now"
          >
            <RefreshCw className={`w-3.5 h-3.5 text-[#81b64c] ${isCompiling ? 'animate-spin' : ''}`} />
            <span>Render</span>
          </button>

          {/* Download PDF - ONLY DOWNLOADS WHEN CLICKED */}
          <a
            href={pdfUrl}
            download="ATS_Resume.pdf"
            className="btn-chess-green px-3.5 py-1.5 text-xs font-black uppercase space-x-1.5"
            title="Download compiled ATS-friendly PDF"
          >
            <Download className="w-3.5 h-3.5 stroke-[3]" />
            <span>PDF</span>
          </a>

          {/* Download TeX */}
          <a
            href={texUrl}
            download="ATS_Resume.tex"
            className="btn-chess-dark px-3 py-1.5 text-xs font-black uppercase space-x-1"
            title="Download raw LaTeX source"
          >
            <FileText className="w-3.5 h-3.5" />
            <span>.tex</span>
          </a>
        </div>
      </div>

      {/* Compile Warning Banner (if any) */}
      {compileError && (
        <div className="bg-[#291717] border border-[#ca3431] rounded-xl p-3 flex items-start space-x-2 text-xs text-[#dc4542] flex-shrink-0">
          <AlertTriangle className="w-4 h-4 flex-shrink-0 mt-0.5" />
          <div className="space-y-0.5">
            <span className="font-extrabold uppercase">Compilation Notice:</span>
            <p className="font-mono text-[11px] leading-tight text-[#f39c9a]">{compileError}</p>
          </div>
        </div>
      )}

      {/* Main Preview Container with Independent Scrollbar */}
      <div className="flex-1 min-h-0 bg-[#141311] rounded-xl border border-[#383632] overflow-y-auto preview-scrollbar p-4 flex flex-col items-center space-y-6 shadow-inner">
        {pages.length === 0 && (
          <div className="text-xs text-[#9e9c97] font-bold py-16 text-center" data-job-id={jobId}>
            No preview available. Fix the compilation issue above, or download the .tex source.
          </div>
        )}
        {pages.map((imgUrl, idx) => (
          <div
            key={idx}
            className="flex flex-col items-center space-y-2 w-full max-w-[850px] transition-all duration-150"
            style={{
              width: `${zoom}%`,
              maxWidth: `${(850 * zoom) / 100}px`,
            }}
          >
            {pages.length > 1 && (
              <div className="text-[10px] font-black uppercase text-[#9e9c97] tracking-wider self-start pl-1 flex items-center space-x-1.5">
                <span className="w-2 h-2 rounded-full bg-[#81b64c]" />
                <span>Page {idx + 1} of {pages.length}</span>
              </div>
            )}
            <div className="w-full shadow-[0_12px_36px_rgba(0,0,0,0.6)] rounded-sm overflow-hidden border border-[#383632] bg-white">
              <img
                src={imgUrl}
                alt={`Resume Page ${idx + 1}`}
                className="w-full h-auto block select-none pointer-events-none"
                loading="eager"
              />
            </div>
          </div>
        ))}
      </div>

      {/* Custom Scrollbar Styles */}
      <style>{`
        .preview-scrollbar::-webkit-scrollbar {
          width: 8px;
        }
        .preview-scrollbar::-webkit-scrollbar-track {
          background: #181715;
          border-radius: 4px;
        }
        .preview-scrollbar::-webkit-scrollbar-thumb {
          background: #383632;
          border-radius: 4px;
          border: 1px solid #23221f;
        }
        .preview-scrollbar::-webkit-scrollbar-thumb:hover {
          background: #81b64c;
        }
      `}</style>
    </div>
  );
};
