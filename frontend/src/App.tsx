import React, { useState, useEffect, useRef } from 'react';
import {
  FileCheck2,
  Sparkles,
  ArrowRight,
  ArrowDown,
  AlertCircle,
  BookOpen,
  Check,
  ExternalLink
} from 'lucide-react';
import { StretchLevel, fetchSessionStatus, createJob, getJob, ResumeJob } from './lib/api';
import { StepStretch } from './components/wizard/StepStretch';
import { StepResult } from './components/wizard/StepResult';
import { FeedbackGate } from './components/wizard/FeedbackGate';

export const App: React.FC = () => {
  const [sessionToken, setSessionToken] = useState<string>('');
  const [genCount, setGenCount] = useState<number>(0);
  const [maxGen, setMaxGen] = useState<number>(2);
  const [isLimitReached, setIsLimitReached] = useState<boolean>(false);

  // Form State
  const [file, setFile] = useState<File | null>(null);
  const [jdText, setJdText] = useState<string>('');
  const [candidateContext, setCandidateContext] = useState<string>('');
  const [stretchLevel, setStretchLevel] = useState<StretchLevel>('moderate');

  // Pipeline execution state
  const [isProcessing, setIsProcessing] = useState<boolean>(false);
  const [displayPct, setDisplayPct] = useState<number>(0);
  const [progressMsg, setProgressMsg] = useState<string>('Initiating pipeline engine...');
  const [completedJob, setCompletedJob] = useState<ResumeJob | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const startTimeRef = useRef<number>(0);
  const backendPctRef = useRef<number>(0);

  // Load session status
  const loadStatus = async () => {
    try {
      const data = await fetchSessionStatus();
      setSessionToken(data.session_token);
      setGenCount(data.generation_count);
      setMaxGen(data.max_generations);
      if (!data.can_generate) {
        setIsLimitReached(true);
      }
    } catch (err) {
      console.warn('Backend session status unavailable, proceeding in standalone mode', err);
    }
  };

  useEffect(() => {
    loadStatus();
  }, []);

  // Smooth Fast-Start (0-75% in 5.5s) + Engaging Crawl Timer
  useEffect(() => {
    if (!isProcessing) return;

    const timer = setInterval(() => {
      const elapsed = Date.now() - startTimeRef.current;
      setDisplayPct((prev) => {
        if (prev >= 100) return 100;
        let target = prev;
        if (elapsed <= 5500) {
          // Fast start: Curve smoothly from 8% to 75% in 5.5 seconds
          const t = elapsed / 5500;
          const easeOut = 1 - Math.pow(1 - t, 2.2);
          target = 8 + easeOut * (75 - 8);
        } else {
          // Slow progression: Consuming actual time until completion
          const slowElapsed = elapsed - 5500;
          const crawl = (1 - Math.exp(-slowElapsed / 20000)) * 19;
          target = 75 + crawl;
        }

        // Incorporate actual backend progress if ahead
        if (backendPctRef.current > target) {
          target = backendPctRef.current;
        }

        // Monotonic progression capped at 95% until complete
        const nextVal = Math.min(95, Math.max(prev, target));
        return Math.round(nextVal * 10) / 10;
      });
    }, 40);

    return () => clearInterval(timer);
  }, [isProcessing]);

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      setFile(e.target.files[0]);
    }
  };

  const handleGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) {
      setErrorMsg('Please upload your existing resume (PDF, DOCX, or TXT).');
      return;
    }
    if (!jdText.trim()) {
      setErrorMsg('Please paste the target job description.');
      return;
    }

    setErrorMsg(null);
    setIsProcessing(true);
    startTimeRef.current = Date.now();
    backendPctRef.current = 10;
    setDisplayPct(8);
    setProgressMsg('Uploading inputs and starting parser...');

    try {
      const { job_id } = await createJob(file, jdText, candidateContext, stretchLevel);

      // Connect to WebSocket stream
      const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      const wsUrl = `${protocol}//${window.location.host}/api/v1/jobs/${job_id}/stream`;
      const ws = new WebSocket(wsUrl);

      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          if (data.pct) {
            backendPctRef.current = data.pct;
          }
          if (data.message) setProgressMsg(data.message);

          if (data.stage === 'done') {
            wsCleanlyDone = true;
            clearTimeout(watchdog);
            ws.close();
            getJob(job_id).then((finalJob) => {
              setDisplayPct(100);
              setProgressMsg('Tailoring complete! Generating live preview...');
              setTimeout(() => {
                setCompletedJob(finalJob);
                setIsProcessing(false);
                loadStatus();
              }, 450);
            });
          } else if (data.stage === 'failed') {
            wsCleanlyDone = true;
            clearTimeout(watchdog);
            ws.close();
            setIsProcessing(false);
            setDisplayPct(0);
            setErrorMsg(data.message || 'Pipeline encountered an error.');
          }
        } catch (e) {
          console.error(e);
        }
      };

      let wsCleanlyDone = false;

      // Watchdog: Fall back to direct polling if WebSocket hasn't completed within 45s
      const watchdog = setTimeout(async () => {
        if (!wsCleanlyDone) {
          try {
            const polled = await getJob(job_id);
            if (polled.status === 'done') {
              wsCleanlyDone = true;
              ws.close();
              setDisplayPct(100);
              setProgressMsg('Tailoring complete! Generating live preview...');
              setTimeout(() => {
                setCompletedJob(polled);
                setIsProcessing(false);
                loadStatus();
              }, 450);
              return;
            } else if (polled.status === 'failed') {
              wsCleanlyDone = true;
              ws.close();
              setIsProcessing(false);
              setDisplayPct(0);
              setErrorMsg(polled.error_message || 'Pipeline failed.');
              return;
            }
          } catch (_) {}
          startPolling();
        }
      }, 45000);

      // --- Polling fallback (caps at 60 attempts = 90s max) ---
      const startPolling = () => {
        if (wsCleanlyDone) return;
        let pollCount = 0;
        const MAX_POLLS = 60;
        const pollInterval = setInterval(async () => {
          pollCount++;
          if (pollCount > MAX_POLLS) {
            clearInterval(pollInterval);
            setIsProcessing(false);
            setDisplayPct(0);
            setErrorMsg('Pipeline timed out. Please try again.');
            return;
          }
          try {
            const polled = await getJob(job_id);
            if (polled.status === 'done') {
              clearInterval(pollInterval);
              clearTimeout(watchdog);
              setDisplayPct(100);
              setProgressMsg('Tailoring complete! Generating live preview...');
              setTimeout(() => {
                setCompletedJob(polled);
                setIsProcessing(false);
                loadStatus();
              }, 450);
            } else if (polled.status === 'failed') {
              clearInterval(pollInterval);
              clearTimeout(watchdog);
              setIsProcessing(false);
              setDisplayPct(0);
              setErrorMsg(polled.error_message || 'Pipeline failed.');
            }
          } catch (_) { /* network hiccup – keep polling */ }
        }, 1500);
      };

      ws.onerror = () => {
        // WebSocket failed to connect or dropped — start polling
        startPolling();
      };

      ws.onclose = () => {
        // If WS closed but we never marked done via ws.onmessage, start polling once
        if (!wsCleanlyDone) {
          startPolling();
        }
      };
    } catch (err: any) {
      setIsProcessing(false);
      setDisplayPct(0);
      if (err.message && err.message.includes('limit reached')) {
        setIsLimitReached(true);
      } else {
        setErrorMsg(err.message || 'An error occurred during submission.');
      }
    }
  };

  const handleReset = () => {
    setCompletedJob(null);
    setFile(null);
    setJdText('');
    setCandidateContext('');
    setIsProcessing(false);
    setDisplayPct(0);
    loadStatus();
  };

  const sampleJD = () => {
    setJdText(`Senior Backend Engineer
We are seeking an engineer experienced in Python, FastAPI, Docker, and Kubernetes.
Responsibilities:
- Architect scalable REST APIs and distributed microservices.
- Optimize PostgreSQL query performance and caching strategies with Redis.
- Collaborate with DevOps to maintain CI/CD pipelines.
Requirements:
- 3+ years in backend engineering.
- Proficient in Python, containerization, and relational databases.`);
  };

  const scrollToBuilder = () => {
    const el = document.getElementById('resume-builder-section');
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  };

  return (
    <div className="min-h-screen bg-[#1b1a17] text-white flex flex-col font-sans selection:bg-[#81b64c] selection:text-white">
      {/* Chess.com Style Top Navbar */}
      <header className="bg-[#262522] border-b border-[#383632] sticky top-0 z-50">
        <div className="max-w-6xl mx-auto px-4 h-15 flex items-center justify-between">
          <div className="flex items-center space-x-3">
            <img
              src="/app-icon.png"
              alt="ShortListAI Logo"
              className="w-9 h-9 rounded-full object-contain"
            />
            <div className="flex items-center space-x-2">
              <span className="font-black text-lg tracking-wider uppercase text-white">
                SHORT<span className="text-[#81b64c]">LISTAI</span>
              </span>
              <span className="text-[10px] font-black uppercase px-2 py-0.5 rounded bg-[#383632] text-[#81b64c] border border-[#484540]">
                Beta
              </span>
            </div>
          </div>

          <div className="flex items-center space-x-4">
            <div className="bg-[#21201d] border border-[#383632] px-3 py-1.5 rounded-lg flex items-center space-x-2 text-xs font-bold shadow-[0_2px_0_#1b1a17]">
              <Sparkles className="w-3.5 h-3.5 text-[#81b64c]" />
              <span className="text-[#c3c1be] uppercase tracking-wider text-[11px]">Free Builds:</span>
              <span className="text-white font-extrabold">{maxGen - genCount} / {maxGen}</span>
            </div>
            <a
              href="https://old.reddit.com/r/EngineeringResumes/wiki/index"
              target="_blank"
              rel="noreferrer"
              className="text-xs text-[#9e9c97] hover:text-white transition hidden sm:flex items-center space-x-1.5 font-bold"
            >
              <BookOpen className="w-3.5 h-3.5" />
              <span>Resume Guide</span>
            </a>
          </div>
        </div>
      </header>

      {/* Main Container */}
      <main className={`flex-1 w-full mx-auto p-3 sm:p-5 lg:p-6 transition-all duration-300 ${completedJob ? 'max-w-[1920px]' : 'max-w-6xl'}`}>
        {isLimitReached && !completedJob ? (
          <FeedbackGate sessionToken={sessionToken} onReset={() => setIsLimitReached(false)} />
        ) : completedJob ? (
          <StepResult job={completedJob} onNewResume={handleReset} />
        ) : isProcessing ? (
          /* Processing Screen */
          <div className="max-w-md mx-auto py-16 text-center space-y-6 chess-panel p-8">
            <div className="w-16 h-16 rounded-2xl bg-[#302e2b] border-2 border-[#81b64c] flex items-center justify-center mx-auto shadow-[0_4px_0_#537b2b] animate-pulse">
              <Sparkles className="w-8 h-8 text-[#81b64c]" />
            </div>

            <div className="space-y-1.5">
              <h2 className="text-xl font-black text-white uppercase tracking-wider">
                Analyzing & Tailoring Resume
              </h2>
              <p className="text-xs font-medium text-[#c3c1be]">{progressMsg}</p>
            </div>

            {/* Progress Bar */}
            <div className="space-y-2.5">
              <div className="relative w-full bg-[#1b1a17] h-4.5 rounded-full overflow-hidden border border-[#383632] p-0.5 shadow-inner">
                {/* 1. Unfinished Track with Smooth Blended Green Glow (placed at z-0, seamlessly behind the slider tip) */}
                {displayPct < 100 && (
                  <div
                    className="absolute top-0.5 bottom-0.5 right-0.5 pointer-events-none z-0 overflow-hidden rounded-r-full"
                    style={{
                      left: `${Math.max(0, displayPct - 2)}%`,
                    }}
                  >
                    {/* Seamless pulsing ambient glow fading smoothly from slider tip across the track */}
                    <div className="w-full h-full animate-unfinished-glow bg-gradient-to-r from-[#81b64c]/45 via-[#81b64c]/18 to-[#81b64c]/5 rounded-r-full" />

                    {/* Gentle continuous light sweep across the unfinished space */}
                    <div className="absolute inset-0 w-full h-full animate-track-shimmer bg-gradient-to-r from-transparent via-[#81b64c]/25 to-transparent" />
                  </div>
                )}

                {/* 2. Filled Green Progress Bar (z-10, smoothly sits over the track glow) */}
                <div
                  className="bg-[#81b64c] h-full rounded-full transition-all duration-150 ease-out relative z-10 flex items-center justify-end shadow-[0_0_12px_rgba(129,182,76,0.8),_4px_0_12px_rgba(129,182,76,0.6)]"
                  style={{ width: `${Math.min(100, Math.max(0, displayPct))}%` }}
                >
                  {/* Glowing energy beacon at the leading tip of the slider */}
                  {displayPct > 4 && displayPct < 99 && (
                    <div className="w-1.5 h-1.5 rounded-full bg-white mr-0.5 opacity-90 animate-pulse shadow-[0_0_6px_#ffffff]" />
                  )}
                </div>
              </div>

              <div className="flex items-center justify-between text-xs font-mono font-bold">
                <div className="flex items-center space-x-1.5 text-[#9e9c97]">
                  <span className="w-2 h-2 rounded-full bg-[#81b64c] animate-ping inline-block" />
                  <span className="tracking-wide">AI OPTIMIZATION ENGINE</span>
                </div>
                <div className="text-[#81b64c] tracking-wider">
                  {Math.round(displayPct)}% COMPLETED
                </div>
              </div>
            </div>
          </div>
        ) : (
          /* Landing Screen & Resume Tailoring Workflow */
          <div className="space-y-10 sm:space-y-12">
            {/* Redesigned Two-Column Hero Section */}
            <section aria-label="Hero Overview" className="pt-2 sm:pt-4">
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 lg:gap-10 items-center">
                {/* Left Column: Brand Copy & Actions */}
                <div className="lg:col-span-7 space-y-4 text-left">
                  {/* Eyebrow */}
                  

                  {/* Main Headline */}
                  <h1 className="text-3xl sm:text-4xl lg:text-[44px] font-black text-white uppercase tracking-tight leading-[1.12]">
                    Get one step closer to getting <span className="text-[#81b64c]">shortlisted</span>.
                  </h1>

                  {/* Supporting Headline */}
                  <p className="text-base sm:text-lg font-extrabold text-[#c3c1be] tracking-wide">
                    Your experience. Tailored for the job.
                  </p>

                  {/* Description */}
                  <div className="text-xs sm:text-sm text-[#9e9c97] leading-relaxed space-y-2.5 max-w-2xl font-normal">
                    <p>
                      ShortListAI is your AI-powered resume tailoring assistant. Upload your existing resume and a job description, and let AI identify relevant experience, strengthen your achievements, and align important keywords to the role.
                    </p>
                    <p>
                      Unlike generic resume generators, ShortListAI works with your actual experience, never inventing qualifications. Fine-tune every section in our live editor and export a professionally formatted, ATS-friendly PDF.
                    </p>
                  </div>

                  {/* Three Compact Supporting Benefits */}
                  <div className="flex flex-wrap items-center gap-2 pt-1 pb-1">
                    <span className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[#21201d] border border-[#383632] text-[#c3c1be] text-xs font-bold shadow-sm">
                      <Check className="w-3.5 h-3.5 text-[#81b64c] stroke-[3]" />
                      <span>Job-specific tailoring</span>
                    </span>
                    <span className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[#21201d] border border-[#383632] text-[#c3c1be] text-xs font-bold shadow-sm">
                      <Check className="w-3.5 h-3.5 text-[#81b64c] stroke-[3]" />
                      <span>Experience-grounded AI</span>
                    </span>
                    <span className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[#21201d] border border-[#383632] text-[#c3c1be] text-xs font-bold shadow-sm">
                      <Check className="w-3.5 h-3.5 text-[#81b64c] stroke-[3]" />
                      <span>ATS-friendly PDF</span>
                    </span>
                    <span className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[#21201d] border border-[#383632] text-[#c3c1be] text-xs font-bold shadow-sm">
                      <Check className="w-3.5 h-3.5 text-[#81b64c] stroke-[3]" />
                      <span>Interactive editing environment</span>
                    </span>
                  </div>

                  {/* Primary CTA & Supporting Microcopy */}
                  <div className="pt-2 space-y-2">
                    <div>
                      <button
                        type="button"
                        onClick={scrollToBuilder}
                        className="btn-chess-green px-7 py-3.5 text-sm sm:text-base font-black uppercase tracking-wider inline-flex items-center justify-center gap-2.5 shadow-lg cursor-pointer transition"
                      >
                        <span>Tailor my resume</span>
                        <ArrowDown className="w-4 h-4 stroke-[3]" />
                      </button>
                    </div>
                    <p className="text-xs text-[#787672] font-medium">
                      Start with your existing resume and a job description.
                    </p>
                  </div>
                </div>

                {/* Right Column: Hero Illustration with Ambient Green Glow */}
                <div className="lg:col-span-5 flex items-center justify-center w-full">
                  <div className="relative w-full max-w-lg lg:max-w-none">
                    {/* Slow Continuous Green Glow Behind Landscape Image */}
                    <div
                      className="absolute -inset-2 sm:-inset-3 bg-gradient-to-r from-[#81b64c]/40 via-[#81b64c]/75 to-[#81b64c]/40 rounded-3xl blur-2xl animate-slow-glow pointer-events-none"
                      aria-hidden="true"
                    />

                    {/* Image Container Card */}
                    <div className="relative z-10 w-full rounded-2xl bg-[#1f1f1f] border border-[#383632] p-2 sm:p-2.5 shadow-[0_4px_0_#141311]">
                      <img
                        src="/images/shortlisted-hero.jpg"
                        alt="ShortListAI workflow: Transforming an unoptimized rejected resume into an ATS-friendly, shortlisted resume"
                        className="w-full h-auto object-contain rounded-xl select-none"
                        loading="eager"
                        width={1024}
                        height={434}
                      />
                    </div>
                  </div>
                </div>
              </div>
            </section>

            {/* Error Message (if any) */}
            {errorMsg && (
              <div className="max-w-4xl mx-auto bg-[#291717] border-2 border-[#ca3431] rounded-xl p-4 flex items-center space-x-3 text-[#dc4542] text-xs font-bold shadow-[0_3px_0_#1b1a17]">
                <AlertCircle className="w-5 h-5 flex-shrink-0" />
                <span>{errorMsg}</span>
              </div>
            )}

            {/* Existing Resume Builder Form Section */}
            <div id="resume-builder-section" className="max-w-4xl mx-auto pt-8 border-t border-[#383632]">
              <form onSubmit={handleGenerate} className="space-y-5">
                {/* Step 1: Upload Resume */}
                <div className="chess-panel p-5 space-y-3">
                  <div className="flex items-center space-x-2 text-white font-extrabold text-sm uppercase tracking-wide">
                    <span className="w-6 h-6 rounded bg-[#3b3834] text-xs font-black flex items-center justify-center text-[#c3c1be]">
                      1
                    </span>
                    <span>Upload Existing <span className="text-[#81b64c]">Resume</span></span>
                  </div>
                  <p className="text-xs text-[#9e9c97]">
                    Supports PDF, DOCX, or TXT format. Your experience, skills, and projects will be automatically extracted and organized.
                  </p>

                  <div className="border-2 border-dashed border-[#45423d] hover:border-[#81b64c] bg-[#21201d] rounded-xl p-6 text-center transition">
                    <input
                      type="file"
                      id="resumeUpload"
                      accept=".pdf,.docx,.txt"
                      onChange={handleFileChange}
                      className="hidden"
                    />
                    <label htmlFor="resumeUpload" className="cursor-pointer space-y-2 block">
                      {file ? (
                        <div className="flex flex-col items-center space-y-1 text-[#81b64c]">
                          <div className="w-10 h-10 rounded-full bg-[#1d2616] border border-[#81b64c] flex items-center justify-center">
                            <Check className="w-6 h-6 stroke-[3]" />
                          </div>
                          <span className="text-sm font-black text-white">{file.name}</span>
                          <span className="text-[11px] text-[#9e9c97]">
                            {(file.size / 1024).toFixed(1)} KB • Click to choose a different file
                          </span>
                        </div>
                      ) : (
                        <>
                          <FileCheck2 className="w-8 h-8 text-[#81b64c] mx-auto" />
                          <span className="text-sm font-bold text-white hover:text-[#95c75f] block transition">
                            Click to browse or drop your resume here
                          </span>
                          <span className="text-[11px] text-[#9e9c97] block uppercase font-mono">
                            PDF, DOCX, or TXT (Max 10MB)
                          </span>
                        </>
                      )}
                    </label>
                  </div>
                </div>

                {/* Step 2: Target Job Description */}
                <div className="chess-panel p-5 space-y-3">
                  <div className="flex justify-between items-center">
                    <div className="flex items-center space-x-2 text-white font-extrabold text-sm uppercase tracking-wide">
                      <span className="w-6 h-6 rounded bg-[#3b3834] text-xs font-black flex items-center justify-center text-[#c3c1be]">
                        2
                      </span>
                      <span>Target Job <span className="text-[#81b64c]">Description</span></span>
                    </div>
                    <button
                      type="button"
                      onClick={sampleJD}
                      className="btn-chess-dark text-[11px] px-2.5 py-1 uppercase"
                    >
                      Paste Sample Job Description
                    </button>
                  </div>
                  <textarea
                    rows={6}
                    required
                    value={jdText}
                    onChange={(e) => setJdText(e.target.value)}
                    placeholder="Paste the job description or role requirements here..."
                    className="chess-input w-full p-3.5 text-xs text-white font-mono leading-relaxed"
                  />
                </div>

                {/* Step 3: Candidate Context */}
                <div className="chess-panel p-5 space-y-3">
                  <div className="flex items-center space-x-2 text-white font-extrabold text-sm uppercase tracking-wide">
                    <span className="w-6 h-6 rounded bg-[#3b3834] text-xs font-black flex items-center justify-center text-[#c3c1be]">
                      3
                    </span>
                    <span>Additional Candidate <span className="text-[#81b64c]">Context</span> <span className="text-[#787672] font-normal normal-case">(Optional)</span></span>
                  </div>
                  <p className="text-xs text-[#9e9c97]">
                    Unlisted side projects, verified metrics (e.g. "improved query latency by 35%"), or specific technologies used.
                  </p>
                  <textarea
                    rows={3}
                    value={candidateContext}
                    onChange={(e) => setCandidateContext(e.target.value)}
                    placeholder="E.g., I also know AWS Lambda and DynamoDB. In my last role, our service handled 50K daily active users..."
                    className="chess-input w-full p-3 text-xs text-white"
                  />
                </div>

                {/* Step 4: Tailoring Strategy / Stretch Level */}
                <div className="chess-panel p-5">
                  <StepStretch value={stretchLevel} onChange={setStretchLevel} />
                </div>

                {/* Action Button */}
                <button
                  type="submit"
                  className="btn-chess-green w-full py-4 text-base font-black uppercase tracking-wider space-x-2"
                >
                  <span>Tailor & Build Resume</span>
                  <ArrowRight className="w-5 h-5 stroke-[3]" />
                </button>
              </form>
            </div>
          </div>
        )}
      </main>

      {/* Footer */}
      <footer className="border-t border-[#383632] bg-[#21201d] py-6 px-4 text-center space-y-1.5">
        <p className="text-xs text-[#c3c1be] font-medium">
          Created by{' '}
          <a
            href="https://www.linkedin.com/in/m-abdullah-iftikhar/"
            target="_blank"
            rel="noreferrer"
            className="text-[#81b64c] hover:underline font-bold inline-flex items-center gap-1 transition"
          >
            <span>Muhammad Abdullah Iftikhar</span>
            <ExternalLink className="w-3 h-3 inline-block stroke-[2.5]" />
          </a>
        </p>
        <p className="text-[11px] text-[#787672]">
          © {new Date().getFullYear()} All Rights Reserved. Built for high-impact, ATS-optimized resumes.
        </p>
      </footer>
    </div>
  );
};

export default App;
