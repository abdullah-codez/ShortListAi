import React from 'react';
import { StretchLevel } from '../../lib/api';
import { Zap, Target, Check } from 'lucide-react';

interface StepStretchProps {
  value: StretchLevel;
  onChange: (val: StretchLevel) => void;
}

export const StepStretch: React.FC<StepStretchProps> = ({ value, onChange }) => {
  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1 border-b border-[#383632] pb-3">
        <div>
          <h3 className="text-base font-extrabold uppercase tracking-wide text-white flex items-center gap-2">
            <span className="w-6 h-6 rounded bg-[#3b3834] text-xs font-black flex items-center justify-center text-[#c3c1be]">
              4
            </span>
            <span>Tailoring <span className="text-[#81b64c]">Strategy</span></span>
          </h3>
          <p className="text-xs text-[#9e9c97] mt-0.5">
            Select your tailoring intensity: balance natural keyword alignment with interview safety.
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {/* Moderate */}
        <div
          onClick={() => onChange('moderate')}
          className={`cursor-pointer rounded-xl p-5 transition-all text-left relative border-2 ${
            value === 'moderate'
              ? 'bg-[#242e1b] border-[#81b64c] shadow-[0_4px_0_#537b2b]'
              : 'bg-[#21201d] border-[#383632] hover:border-[#4d4a44] hover:bg-[#262522] shadow-[0_3px_0_#1b1a17]'
          }`}
        >
          {value === 'moderate' && (
            <div className="absolute top-3.5 right-3.5 w-5 h-5 rounded-full bg-[#81b64c] text-white flex items-center justify-center shadow-md">
              <Check className="w-3.5 h-3.5 stroke-[3]" />
            </div>
          )}
          <div className="flex items-center space-x-3 mb-3">
            <div
              className={`w-9 h-9 rounded-lg flex items-center justify-center border transition-colors ${
                value === 'moderate'
                  ? 'bg-[#1d2616] text-[#81b64c] border-[#81b64c]/40'
                  : 'bg-[#2a2825] text-[#9e9c97] border-[#3e3c37]'
              }`}
            >
              <Zap className="w-5 h-5 fill-current/20" />
            </div>
            <div>
              <div className="text-sm font-black text-white uppercase tracking-wider">Moderate</div>
              <div
                className={`text-[10px] font-bold uppercase ${
                  value === 'moderate' ? 'text-[#81b64c]' : 'text-[#9e9c97]'
                }`}
              >
                Balanced • Recommended
              </div>
            </div>
          </div>
          <p className="text-xs text-[#c3c1be] leading-relaxed mb-3.5">
            Naturally aligns job keywords and strengthens action verbs. Inserts{' '}
            <span className="font-mono text-[#81b64c] font-bold">[X%]</span> metric placeholders where measurable results belong.
          </p>
          <div
            className={`text-[10px] font-extrabold px-2.5 py-1 rounded-md border inline-block uppercase transition-colors ${
              value === 'moderate'
                ? 'text-[#81b64c] bg-[#1d2616] border-[#81b64c]/40'
                : 'text-[#9e9c97] bg-[#1d1c1a] border-[#383632]'
            }`}
          >
            High ATS Pass • Balanced Risk
          </div>
        </div>

        {/* Aggressive */}
        <div
          onClick={() => onChange('aggressive')}
          className={`cursor-pointer rounded-xl p-5 transition-all text-left relative border-2 ${
            value === 'aggressive'
              ? 'bg-[#291717] border-[#ca3431] shadow-[0_4px_0_#8b201e]'
              : 'bg-[#21201d] border-[#383632] hover:border-[#ca3431]/50 hover:bg-[#251e1e] shadow-[0_3px_0_#1b1a17]'
          }`}
        >
          {value === 'aggressive' && (
            <div className="absolute top-3.5 right-3.5 w-5 h-5 rounded-full bg-[#ca3431] text-white flex items-center justify-center shadow-md">
              <Check className="w-3.5 h-3.5 stroke-[3]" />
            </div>
          )}
          <div className="flex items-center space-x-3 mb-3">
            <div
              className={`w-9 h-9 rounded-lg flex items-center justify-center border transition-colors ${
                value === 'aggressive'
                  ? 'bg-[#241414] text-[#fa412d] border-[#ca3431]/40'
                  : 'bg-[#2a2825] text-[#9e9c97] border-[#3e3c37]'
              }`}
            >
              <Target className="w-5 h-5 fill-current/20" />
            </div>
            <div>
              <div className="text-sm font-black text-white uppercase tracking-wider">Aggressive</div>
              <div
                className={`text-[10px] font-bold uppercase ${
                  value === 'aggressive' ? 'text-[#fa412d]' : 'text-[#9e9c97]'
                }`}
              >
                Maximum Keyword Coverage
              </div>
            </div>
          </div>
          <p className="text-xs text-[#c3c1be] leading-relaxed mb-3.5">
            Includes closely related technologies (e.g. Kubernetes if you already have Docker experience) to match comprehensive job requisitions.
          </p>
          <div
            className={`text-[10px] font-extrabold px-2.5 py-1 rounded-md border inline-block uppercase transition-colors ${
              value === 'aggressive'
                ? 'text-[#fa412d] bg-[#241414] border-[#ca3431]/40'
                : 'text-[#9e9c97] bg-[#1d1c1a] border-[#383632]'
            }`}
          >
            Highest Keyword Match • Interview Prep Advised
          </div>
        </div>
      </div>
    </div>
  );
};
