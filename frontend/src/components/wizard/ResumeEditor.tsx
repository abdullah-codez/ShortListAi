import React, { useState } from 'react';
import {
  ResumeAST,
  ContactInfo,
  EducationEntry,
  ExperienceEntry,
  ProjectEntry,
  CertificationEntry,
  SkillCategory
} from '../../lib/api';
import {
  ArrowUp,
  ArrowDown,
  Plus,
  Trash2,
  ChevronDown,
  ChevronUp,
  Building,
  GraduationCap,
  FolderGit2,
  User,
  Layers,
  RefreshCw,
  ExternalLink
} from 'lucide-react';

interface ResumeEditorProps {
  ast: ResumeAST;
  onChange: (updated: ResumeAST) => void;
  onRecompile?: () => void;
  isCompiling?: boolean;
}

export const ResumeEditor: React.FC<ResumeEditorProps> = ({
  ast,
  onChange,
  onRecompile,
  isCompiling = false,
}) => {
  // Collapsed states for each section
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});
  const [newCustomSecName, setNewCustomSecName] = useState('');
  const [showAddMenu, setShowAddMenu] = useState(false);

  const toggleCollapse = (key: string) => {
    setCollapsed((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const defaultTitles: Record<string, string> = {
    experience: 'EXPERIENCE',
    education: 'EDUCATION',
    projects: 'PROJECTS',
    skills: 'TECHNICAL SKILLS',
    certifications: 'CERTIFICATIONS',
    publications: 'PUBLICATIONS',
    awards: 'AWARDS & ACHIEVEMENTS',
    leadership: 'LEADERSHIP & VOLUNTEERING',
    summary: 'SUMMARY',
  };

  const STANDARD_SECTION_KEYS = [
    'experience', 'education', 'projects', 'skills', 'certifications',
    'publications', 'awards', 'leadership', 'summary', 'coursework',
  ];

  const sectionOrder = ast.section_order || [
    'experience',
    'skills',
    'education',
    'projects',
    'certifications',
  ];
  const sectionTitles = ast.section_titles || {};

  const getSectionTitle = (key: string) => {
    return sectionTitles[key] || defaultTitles[key] || key.toUpperCase();
  };

  const updateSectionTitle = (key: string, title: string) => {
    onChange({
      ...ast,
      section_titles: {
        ...(ast.section_titles || {}),
        [key]: title,
      },
    });
  };

  // Reorder sections
  const moveSection = (index: number, direction: 'up' | 'down') => {
    const targetIdx = direction === 'up' ? index - 1 : index + 1;
    if (targetIdx < 0 || targetIdx >= sectionOrder.length) return;
    const newOrder = [...sectionOrder];
    const temp = newOrder[index];
    newOrder[index] = newOrder[targetIdx];
    newOrder[targetIdx] = temp;
    onChange({ ...ast, section_order: newOrder });
  };

  const removeSection = (key: string) => {
    const newOrder = sectionOrder.filter((s) => s !== key);
    // The renderer prints a summary at the top whenever "summary" is NOT in
    // section_order, so removing the section must also clear its text or it
    // stays in the PDF.
    if (key === 'summary') {
      onChange({ ...ast, section_order: newOrder, summary: null });
      return;
    }
    onChange({ ...ast, section_order: newOrder });
  };

  const addSection = (key: string) => {
    if (key === 'custom') {
      if (!newCustomSecName.trim()) return;
      const baseKey = newCustomSecName.trim().toLowerCase().replace(/\s+/g, '_');
      // Never reuse a standard section key (a custom "Projects" would render
      // twice) or overwrite an existing custom section's items.
      let cleanKey = STANDARD_SECTION_KEYS.includes(baseKey) ? `custom_${baseKey}` : baseKey;
      let suffix = 2;
      while ((ast.custom_sections || {})[cleanKey] !== undefined) {
        cleanKey = `${baseKey}_${suffix++}`;
      }
      const updatedCustom = {
        ...(ast.custom_sections || {}),
        [cleanKey]: ['Describe an item for this section'],
      };
      const updatedTitles = {
        ...(ast.section_titles || {}),
        [cleanKey]: newCustomSecName.trim().toUpperCase(),
      };
      const newOrder = sectionOrder.includes(cleanKey) ? sectionOrder : [...sectionOrder, cleanKey];
      setNewCustomSecName('');
      setShowAddMenu(false);
      onChange({
        ...ast,
        custom_sections: updatedCustom,
        section_titles: updatedTitles,
        section_order: newOrder,
      });
      return;
    }

    // Standard section
    let newAst = { ...ast };
    if (key === 'summary' && !newAst.summary) {
      newAst.summary = 'Write a 1-2 sentence summary of your background';
    } else if (key === 'publications' && (!newAst.publications || newAst.publications.length === 0)) {
      newAst.publications = ['Paper Title, Venue (Year)'];
    } else if (key === 'awards' && (!newAst.awards || newAst.awards.length === 0)) {
      newAst.awards = ['Award Title - Organization (Year)'];
    } else if (key === 'leadership' && (!newAst.leadership || newAst.leadership.length === 0)) {
      newAst.leadership = ['Role - Organization (Years)'];
    } else if (key === 'projects' && (!newAst.projects || newAst.projects.length === 0)) {
      newAst.projects = [
        {
          name: 'Project Name',
          technologies: 'Technologies used',
          date_range: '',
          url: '',
          bullets: ['Describe what you built and its impact'],
        },
      ];
    } else if (key === 'certifications' && (!newAst.certifications || newAst.certifications.length === 0)) {
      newAst.certifications = [
        { name: 'Certification Name', issuer: 'Issuing Organization', date: '' },
      ];
    }

    if (!sectionOrder.includes(key)) {
      newAst.section_order = [...sectionOrder, key];
    }
    setShowAddMenu(false);
    onChange(newAst);
  };

  // Contact info helpers
  const handleContactChange = (field: keyof ContactInfo, value: string) => {
    onChange({
      ...ast,
      contact: {
        ...ast.contact,
        [field]: value || null,
      },
    });
  };

  // Experience handlers
  const handleAddExperience = () => {
    const newEntry: ExperienceEntry = {
      company: 'Company Name',
      title: 'Job Title',
      location: '',
      date_range: 'Start -- End',
      bullets: ['Describe an accomplishment'],
    };
    onChange({
      ...ast,
      experience: [newEntry, ...(ast.experience || [])],
    });
  };

  const handleUpdateExperience = (idx: number, field: keyof ExperienceEntry, val: any) => {
    const list = [...(ast.experience || [])];
    list[idx] = { ...list[idx], [field]: val };
    onChange({ ...ast, experience: list });
  };

  const handleDeleteExperience = (idx: number) => {
    const list = ast.experience.filter((_, i) => i !== idx);
    onChange({ ...ast, experience: list });
  };

  const handleMoveExperience = (idx: number, dir: 'up' | 'down') => {
    const target = dir === 'up' ? idx - 1 : idx + 1;
    if (target < 0 || target >= ast.experience.length) return;
    const list = [...ast.experience];
    const temp = list[idx];
    list[idx] = list[target];
    list[target] = temp;
    onChange({ ...ast, experience: list });
  };

  const handleAddExpBullet = (expIdx: number) => {
    const list = [...ast.experience];
    list[expIdx] = { ...list[expIdx], bullets: [...list[expIdx].bullets, 'Describe an accomplishment'] };
    onChange({ ...ast, experience: list });
  };

  const handleUpdateExpBullet = (expIdx: number, bIdx: number, val: string) => {
    const list = [...ast.experience];
    const bList = [...list[expIdx].bullets];
    bList[bIdx] = val;
    list[expIdx] = { ...list[expIdx], bullets: bList };
    onChange({ ...ast, experience: list });
  };

  const handleDeleteExpBullet = (expIdx: number, bIdx: number) => {
    const list = [...ast.experience];
    list[expIdx] = { ...list[expIdx], bullets: list[expIdx].bullets.filter((_, i) => i !== bIdx) };
    onChange({ ...ast, experience: list });
  };

  const handleMoveExpBullet = (expIdx: number, bIdx: number, dir: 'up' | 'down') => {
    const target = dir === 'up' ? bIdx - 1 : bIdx + 1;
    const list = [...ast.experience];
    if (target < 0 || target >= list[expIdx].bullets.length) return;
    const bList = [...list[expIdx].bullets];
    const temp = bList[bIdx];
    bList[bIdx] = bList[target];
    bList[target] = temp;
    list[expIdx] = { ...list[expIdx], bullets: bList };
    onChange({ ...ast, experience: list });
  };

  // Education handlers
  const handleAddEducation = () => {
    const newEntry: EducationEntry = {
      institution: 'University / Institute',
      degree: 'Degree',
      location: '',
      grad_date: '',
      gpa: '',
      details: [],
    };
    onChange({
      ...ast,
      education: [...(ast.education || []), newEntry],
    });
  };

  const handleUpdateEducation = (idx: number, field: keyof EducationEntry, val: any) => {
    const list = [...(ast.education || [])];
    list[idx] = { ...list[idx], [field]: val };
    onChange({ ...ast, education: list });
  };

  const handleDeleteEducation = (idx: number) => {
    const list = ast.education.filter((_, i) => i !== idx);
    onChange({ ...ast, education: list });
  };

  const handleMoveEducation = (idx: number, dir: 'up' | 'down') => {
    const target = dir === 'up' ? idx - 1 : idx + 1;
    if (target < 0 || target >= ast.education.length) return;
    const list = [...ast.education];
    const temp = list[idx];
    list[idx] = list[target];
    list[target] = temp;
    onChange({ ...ast, education: list });
  };

  const handleAddEduDetail = (eduIdx: number) => {
    const list = [...ast.education];
    list[eduIdx] = { ...list[eduIdx], details: [...(list[eduIdx].details || []), 'Honors, minor, thesis, or other detail'] };
    onChange({ ...ast, education: list });
  };

  const handleUpdateEduDetail = (eduIdx: number, dIdx: number, val: string) => {
    const list = [...ast.education];
    const dList = [...(list[eduIdx].details || [])];
    dList[dIdx] = val;
    list[eduIdx] = { ...list[eduIdx], details: dList };
    onChange({ ...ast, education: list });
  };

  const handleDeleteEduDetail = (eduIdx: number, dIdx: number) => {
    const list = [...ast.education];
    list[eduIdx] = { ...list[eduIdx], details: (list[eduIdx].details || []).filter((_, i) => i !== dIdx) };
    onChange({ ...ast, education: list });
  };

  // Projects handlers
  const handleAddProject = () => {
    const newEntry: ProjectEntry = {
      name: 'Project Name',
      technologies: 'Technologies used',
      date_range: '',
      url: '',
      bullets: ['Describe what you built and its impact'],
    };
    onChange({
      ...ast,
      projects: [...(ast.projects || []), newEntry],
    });
  };

  const handleUpdateProject = (idx: number, field: keyof ProjectEntry, val: any) => {
    const list = [...(ast.projects || [])];
    list[idx] = { ...list[idx], [field]: val };
    onChange({ ...ast, projects: list });
  };

  const handleDeleteProject = (idx: number) => {
    const list = ast.projects.filter((_, i) => i !== idx);
    onChange({ ...ast, projects: list });
  };

  const handleMoveProject = (idx: number, dir: 'up' | 'down') => {
    const target = dir === 'up' ? idx - 1 : idx + 1;
    if (target < 0 || target >= ast.projects.length) return;
    const list = [...ast.projects];
    const temp = list[idx];
    list[idx] = list[target];
    list[target] = temp;
    onChange({ ...ast, projects: list });
  };

  const handleAddProjBullet = (projIdx: number) => {
    const list = [...ast.projects];
    list[projIdx] = { ...list[projIdx], bullets: [...list[projIdx].bullets, 'Describe what you built and its impact'] };
    onChange({ ...ast, projects: list });
  };

  const handleUpdateProjBullet = (projIdx: number, bIdx: number, val: string) => {
    const list = [...ast.projects];
    const bList = [...list[projIdx].bullets];
    bList[bIdx] = val;
    list[projIdx] = { ...list[projIdx], bullets: bList };
    onChange({ ...ast, projects: list });
  };

  const handleDeleteProjBullet = (projIdx: number, bIdx: number) => {
    const list = [...ast.projects];
    list[projIdx] = { ...list[projIdx], bullets: list[projIdx].bullets.filter((_, i) => i !== bIdx) };
    onChange({ ...ast, projects: list });
  };

  const handleMoveProjBullet = (projIdx: number, bIdx: number, dir: 'up' | 'down') => {
    const target = dir === 'up' ? bIdx - 1 : bIdx + 1;
    const list = [...ast.projects];
    if (target < 0 || target >= list[projIdx].bullets.length) return;
    const bList = [...list[projIdx].bullets];
    const temp = bList[bIdx];
    bList[bIdx] = bList[target];
    bList[target] = temp;
    list[projIdx] = { ...list[projIdx], bullets: bList };
    onChange({ ...ast, projects: list });
  };

  // Skills helpers & handlers
  const getEffectiveCategories = (skills?: any): SkillCategory[] => {
    if (!skills) return [];
    if (skills.categories && skills.categories.length > 0) {
      return skills.categories;
    }
    const synthesized: SkillCategory[] = [];
    if (skills.languages && typeof skills.languages === 'string' && skills.languages.trim()) {
      synthesized.push({ category_name: 'Languages', skills: skills.languages.trim() });
    }
    if (skills.frameworks && typeof skills.frameworks === 'string' && skills.frameworks.trim()) {
      synthesized.push({ category_name: 'Frameworks & Libraries', skills: skills.frameworks.trim() });
    }
    if (skills.tools && typeof skills.tools === 'string' && skills.tools.trim()) {
      synthesized.push({ category_name: 'Developer Tools', skills: skills.tools.trim() });
    }
    if (skills.cloud && typeof skills.cloud === 'string' && skills.cloud.trim()) {
      synthesized.push({ category_name: 'Cloud & Infrastructure', skills: skills.cloud.trim() });
    }
    return synthesized;
  };

  const syncSkills = (cats: SkillCategory[], extraCoursework?: string | null) => {
    let languages = '';
    let frameworks = '';
    let tools = '';
    let cloud = '';

    for (const cat of cats) {
      const nameLower = cat.category_name.toLowerCase();
      if (nameLower.includes('language') || nameLower.includes('programming')) {
        languages = languages ? `${languages}, ${cat.skills}` : cat.skills;
      } else if (nameLower.includes('framework') || nameLower.includes('librar')) {
        frameworks = frameworks ? `${frameworks}, ${cat.skills}` : cat.skills;
      } else if (nameLower.includes('cloud') || nameLower.includes('infra')) {
        cloud = cloud ? `${cloud}, ${cat.skills}` : cat.skills;
      } else if (nameLower.includes('tool') || nameLower.includes('developer')) {
        tools = tools ? `${tools}, ${cat.skills}` : cat.skills;
      }
    }

    // Flat fields are derived from the current categories only. Falling back
    // to the previous values meant that deleting the last category brought
    // the deleted skills back (both in this editor, which re-synthesizes
    // categories from the flat fields, and in the rendered PDF).
    return {
      ...ast.skills,
      categories: cats,
      languages,
      frameworks,
      tools,
      cloud: cloud || null,
      coursework: extraCoursework !== undefined ? extraCoursework : (ast.skills?.coursework || null),
    };
  };

  const handleAddSkillCategory = () => {
    const currentCats = getEffectiveCategories(ast.skills);
    const newCat: SkillCategory = {
      category_name: 'Category',
      skills: '',
    };
    const cats = [...currentCats, newCat];
    onChange({
      ...ast,
      skills: syncSkills(cats),
    });
  };

  const handleUpdateSkillCategory = (idx: number, field: keyof SkillCategory, val: string) => {
    const currentCats = [...getEffectiveCategories(ast.skills)];
    if (!currentCats[idx]) return;
    currentCats[idx] = { ...currentCats[idx], [field]: val };
    onChange({
      ...ast,
      skills: syncSkills(currentCats),
    });
  };

  const handleDeleteSkillCategory = (idx: number) => {
    const currentCats = getEffectiveCategories(ast.skills);
    const cats = currentCats.filter((_, i) => i !== idx);
    onChange({
      ...ast,
      skills: syncSkills(cats),
    });
  };

  const handleMoveSkillCategory = (idx: number, dir: 'up' | 'down') => {
    const target = dir === 'up' ? idx - 1 : idx + 1;
    const cats = [...getEffectiveCategories(ast.skills)];
    if (target < 0 || target >= cats.length) return;
    const temp = cats[idx];
    cats[idx] = cats[target];
    cats[target] = temp;
    onChange({
      ...ast,
      skills: syncSkills(cats),
    });
  };

  // Certifications handlers
  const handleAddCert = () => {
    const newCert: CertificationEntry = {
      name: 'Certification Name',
      issuer: 'Issuing Organization',
      date: '',
    };
    onChange({
      ...ast,
      certifications: [...(ast.certifications || []), newCert],
    });
  };

  const handleUpdateCert = (idx: number, field: keyof CertificationEntry, val: string) => {
    const list = [...(ast.certifications || [])];
    list[idx] = { ...list[idx], [field]: val };
    onChange({ ...ast, certifications: list });
  };

  const handleDeleteCert = (idx: number) => {
    const list = ast.certifications.filter((_, i) => i !== idx);
    onChange({ ...ast, certifications: list });
  };

  // String list sections (Publications, Awards, Leadership)
  const handleAddStringItem = (field: 'publications' | 'awards' | 'leadership') => {
    const defaults = {
      publications: 'Paper Title, Conference / Journal 2024',
      awards: 'Award Title - Organization / Recognition 2024',
      leadership: 'Role / Position - Organization or Activity details 2024',
    };
    onChange({
      ...ast,
      [field]: [...(ast[field] || []), defaults[field]],
    });
  };

  const handleUpdateStringItem = (field: 'publications' | 'awards' | 'leadership', idx: number, val: string) => {
    const list = [...(ast[field] || [])];
    list[idx] = val;
    onChange({ ...ast, [field]: list });
  };

  const handleDeleteStringItem = (field: 'publications' | 'awards' | 'leadership', idx: number) => {
    const list = (ast[field] || []).filter((_, i) => i !== idx);
    onChange({ ...ast, [field]: list });
  };

  // Custom sections
  const handleAddCustomItem = (secKey: string) => {
    const custom = { ...(ast.custom_sections || {}) };
    custom[secKey] = [...(custom[secKey] || []), 'New bullet item for this section.'];
    onChange({ ...ast, custom_sections: custom });
  };

  const handleUpdateCustomItem = (secKey: string, idx: number, val: string) => {
    const custom = { ...(ast.custom_sections || {}) };
    const items = [...(custom[secKey] || [])];
    items[idx] = val;
    custom[secKey] = items;
    onChange({ ...ast, custom_sections: custom });
  };

  const handleDeleteCustomItem = (secKey: string, idx: number) => {
    const custom = { ...(ast.custom_sections || {}) };
    custom[secKey] = (custom[secKey] || []).filter((_, i) => i !== idx);
    onChange({ ...ast, custom_sections: custom });
  };

  return (
    <div className="space-y-4 text-xs font-sans">
      {/* 1. Header & Contact Information */}
      <div className="chess-panel p-4 space-y-3 border-2 border-[#45423d]">
        <div className="flex items-center justify-between border-b border-[#383632] pb-2">
          <div className="flex items-center space-x-2 text-white font-black uppercase tracking-wider text-xs">
            <User className="w-4 h-4 text-[#81b64c]" />
            <span>Contact & Header Info</span>
          </div>
          <span className="text-[10px] text-[#9e9c97] font-mono">Always at top</span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          <div>
            <label className="block text-[10px] font-black uppercase text-[#9e9c97] mb-1">
              Full Name *
            </label>
            <input
              type="text"
              value={ast.contact.name || ''}
              onChange={(e) => handleContactChange('name', e.target.value)}
              placeholder="e.g. Abdullah Iftikhar"
              className="input-box"
            />
          </div>

          <div>
            <label className="block text-[10px] font-black uppercase text-[#9e9c97] mb-1">
              Email Address *
            </label>
            <input
              type="email"
              value={ast.contact.email || ''}
              onChange={(e) => handleContactChange('email', e.target.value)}
              placeholder="e.g. name@example.com"
              className="input-box"
            />
          </div>

          <div>
            <label className="block text-[10px] font-black uppercase text-[#9e9c97] mb-1">
              Phone Number
            </label>
            <input
              type="text"
              value={ast.contact.phone || ''}
              onChange={(e) => handleContactChange('phone', e.target.value)}
              placeholder="e.g. +1 555-0199"
              className="input-box"
            />
          </div>

          <div>
            <label className="block text-[10px] font-black uppercase text-[#9e9c97] mb-1">
              Location
            </label>
            <input
              type="text"
              value={ast.contact.location || ''}
              onChange={(e) => handleContactChange('location', e.target.value)}
              placeholder="e.g. San Francisco, CA"
              className="input-box"
            />
          </div>

          <div>
            <label className="block text-[10px] font-black uppercase text-[#9e9c97] mb-1">
              LinkedIn
            </label>
            <input
              type="text"
              value={ast.contact.linkedin || ''}
              onChange={(e) => handleContactChange('linkedin', e.target.value)}
              placeholder="linkedin.com/in/username"
              className="input-box"
            />
          </div>

          <div>
            <label className="block text-[10px] font-black uppercase text-[#9e9c97] mb-1">
              GitHub
            </label>
            <input
              type="text"
              value={ast.contact.github || ''}
              onChange={(e) => handleContactChange('github', e.target.value)}
              placeholder="github.com/username"
              className="input-box"
            />
          </div>

          <div>
            <label className="block text-[10px] font-black uppercase text-[#9e9c97] mb-1">
              Portfolio / Website
            </label>
            <input
              type="text"
              value={ast.contact.portfolio || ''}
              onChange={(e) => handleContactChange('portfolio', e.target.value)}
              placeholder="myportfolio.dev"
              className="input-box"
            />
          </div>

          <div>
            <label className="block text-[10px] font-black uppercase text-[#9e9c97] mb-1">
              Work Authorization
            </label>
            <input
              type="text"
              value={ast.contact.work_auth || ''}
              onChange={(e) => handleContactChange('work_auth', e.target.value)}
              placeholder="e.g. US Citizen / Authorized to work"
              className="input-box"
            />
          </div>

          <div>
            <label className="block text-[10px] font-black uppercase text-[#9e9c97] mb-1">
              Clearance (Optional)
            </label>
            <input
              type="text"
              value={ast.contact.clearance || ''}
              onChange={(e) => handleContactChange('clearance', e.target.value)}
              placeholder="e.g. Secret Clearance"
              className="input-box"
            />
          </div>
        </div>
      </div>

      {/* 2. Reorderable & Editable Resume Sections */}
      <div className="space-y-4">
        {sectionOrder.map((secKey, index) => {
          const isFirst = index === 0;
          const isLast = index === sectionOrder.length - 1;
          const isCollapsed = !!collapsed[secKey];
          const title = getSectionTitle(secKey);

          return (
            <div
              key={secKey}
              className="chess-panel p-4 space-y-3 border border-[#383632] hover:border-[#4f4c47] transition"
            >
              {/* Section Header Controls */}
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#383632] pb-2">
                <div className="flex items-center space-x-2 flex-1 min-w-[200px]">
                  {/* Reorder Arrows */}
                  <div className="flex items-center space-x-0.5 bg-[#21201d] p-0.5 rounded border border-[#383632]">
                    <button
                      type="button"
                      disabled={isFirst}
                      onClick={() => moveSection(index, 'up')}
                      title="Move Section Up"
                      className="p-1 hover:text-white disabled:opacity-20 text-[#9e9c97] transition"
                    >
                      <ArrowUp className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      disabled={isLast}
                      onClick={() => moveSection(index, 'down')}
                      title="Move Section Down"
                      className="p-1 hover:text-white disabled:opacity-20 text-[#9e9c97] transition"
                    >
                      <ArrowDown className="w-3.5 h-3.5" />
                    </button>
                  </div>

                  {/* Section Title Box (User Editable) */}
                  <div className="flex-1">
                    <input
                      type="text"
                      value={title}
                      onChange={(e) => updateSectionTitle(secKey, e.target.value)}
                      className="bg-transparent border-b border-transparent hover:border-[#81b64c] focus:border-[#81b64c] text-white font-black text-sm uppercase tracking-wider px-1 py-0.5 outline-none transition w-full"
                      title="Click to edit section title"
                    />
                  </div>
                </div>

                <div className="flex items-center space-x-2">
                  <button
                    type="button"
                    onClick={() => removeSection(secKey)}
                    className="p-1.5 text-[#ca3431] hover:text-red-400 hover:bg-[#2b1717] rounded transition"
                    title="Remove Section"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => toggleCollapse(secKey)}
                    className="p-1.5 text-[#9e9c97] hover:text-white hover:bg-[#21201d] rounded transition"
                    title={isCollapsed ? 'Expand Section' : 'Collapse Section'}
                  >
                    {isCollapsed ? (
                      <ChevronDown className="w-4 h-4" />
                    ) : (
                      <ChevronUp className="w-4 h-4" />
                    )}
                  </button>
                </div>
              </div>

              {/* Section Body */}
              {!isCollapsed && (
                <div className="pt-1">
                  {/* === EXPERIENCE SECTION === */}
                  {secKey === 'experience' && (
                    <div className="space-y-4">
                      {(ast.experience || []).map((job, jobIdx) => (
                        <div
                          key={jobIdx}
                          className="bg-[#21201d] p-3.5 rounded-xl border border-[#383632] space-y-3"
                        >
                          <div className="flex items-center justify-between border-b border-[#302e2b] pb-2">
                            <div className="flex items-center space-x-2">
                              <Building className="w-3.5 h-3.5 text-[#81b64c]" />
                              <span className="font-extrabold text-white text-xs">
                                Job #{jobIdx + 1}
                              </span>
                            </div>
                            <div className="flex items-center space-x-1">
                              <button
                                type="button"
                                disabled={jobIdx === 0}
                                onClick={() => handleMoveExperience(jobIdx, 'up')}
                                className="p-1 text-[#9e9c97] hover:text-white disabled:opacity-20"
                                title="Move Job Up"
                              >
                                <ArrowUp className="w-3 h-3" />
                              </button>
                              <button
                                type="button"
                                disabled={jobIdx === (ast.experience || []).length - 1}
                                onClick={() => handleMoveExperience(jobIdx, 'down')}
                                className="p-1 text-[#9e9c97] hover:text-white disabled:opacity-20"
                                title="Move Job Down"
                              >
                                <ArrowDown className="w-3 h-3" />
                              </button>
                              <button
                                type="button"
                                onClick={() => handleDeleteExperience(jobIdx)}
                                className="p-1 text-[#ca3431] hover:text-red-400"
                                title="Delete Job"
                              >
                                <Trash2 className="w-3 h-3" />
                              </button>
                            </div>
                          </div>

                          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                            <div>
                              <label className="block text-[10px] font-black uppercase text-[#9e9c97] mb-1">
                                Company Name
                              </label>
                              <input
                                type="text"
                                value={job.company}
                                onChange={(e) =>
                                  handleUpdateExperience(jobIdx, 'company', e.target.value)
                                }
                                placeholder="Company Name"
                                className="input-box"
                              />
                            </div>
                            <div>
                              <label className="block text-[10px] font-black uppercase text-[#9e9c97] mb-1">
                                Job Title
                              </label>
                              <input
                                type="text"
                                value={job.title}
                                onChange={(e) =>
                                  handleUpdateExperience(jobIdx, 'title', e.target.value)
                                }
                                placeholder="Job Title"
                                className="input-box"
                              />
                            </div>
                            <div>
                              <label className="block text-[10px] font-black uppercase text-[#9e9c97] mb-1">
                                Location
                              </label>
                              <input
                                type="text"
                                value={job.location || ''}
                                onChange={(e) =>
                                  handleUpdateExperience(jobIdx, 'location', e.target.value)
                                }
                                placeholder="City, ST"
                                className="input-box"
                              />
                            </div>
                            <div>
                              <label className="block text-[10px] font-black uppercase text-[#9e9c97] mb-1">
                                Date Range
                              </label>
                              <input
                                type="text"
                                value={job.date_range}
                                onChange={(e) =>
                                  handleUpdateExperience(jobIdx, 'date_range', e.target.value)
                                }
                                placeholder="Jun 2022 – Present"
                                className="input-box"
                              />
                            </div>
                          </div>

                          {/* Bullets */}
                          <div className="space-y-2 pt-1">
                            <label className="block text-[10px] font-black uppercase text-[#81b64c]">
                              Bullet Points ({job.bullets.length})
                            </label>
                            {job.bullets.map((bullet, bIdx) => (
                              <div key={bIdx} className="flex items-start space-x-1.5">
                                <div className="flex flex-col space-y-0.5 pt-1.5">
                                  <button
                                    type="button"
                                    disabled={bIdx === 0}
                                    onClick={() => handleMoveExpBullet(jobIdx, bIdx, 'up')}
                                    className="text-[#9e9c97] hover:text-white disabled:opacity-20"
                                    title="Move Bullet Up"
                                  >
                                    <ArrowUp className="w-3 h-3" />
                                  </button>
                                  <button
                                    type="button"
                                    disabled={bIdx === job.bullets.length - 1}
                                    onClick={() => handleMoveExpBullet(jobIdx, bIdx, 'down')}
                                    className="text-[#9e9c97] hover:text-white disabled:opacity-20"
                                    title="Move Bullet Down"
                                  >
                                    <ArrowDown className="w-3 h-3" />
                                  </button>
                                </div>
                                <textarea
                                  value={bullet}
                                  onChange={(e) =>
                                    handleUpdateExpBullet(jobIdx, bIdx, e.target.value)
                                  }
                                  rows={2}
                                  className="textarea-box flex-1"
                                />
                                <button
                                  type="button"
                                  onClick={() => handleDeleteExpBullet(jobIdx, bIdx)}
                                  className="p-1.5 text-[#ca3431] hover:text-red-400 mt-1"
                                  title="Delete Bullet"
                                >
                                  <Trash2 className="w-3.5 h-3.5" />
                                </button>
                              </div>
                            ))}

                            <button
                              type="button"
                              onClick={() => handleAddExpBullet(jobIdx)}
                              className="btn-chess-dark px-3 py-1.5 text-[11px] font-extrabold uppercase space-x-1 mt-1"
                            >
                              <Plus className="w-3 h-3 text-[#81b64c]" />
                              <span>Add Bullet Point</span>
                            </button>
                          </div>
                        </div>
                      ))}

                      <button
                        type="button"
                        onClick={handleAddExperience}
                        className="btn-chess-green px-4 py-2 text-xs font-black uppercase space-x-1.5 w-full sm:w-auto"
                      >
                        <Plus className="w-4 h-4 stroke-[3]" />
                        <span>Add Job / Experience</span>
                      </button>
                    </div>
                  )}

                  {/* === EDUCATION SECTION === */}
                  {secKey === 'education' && (
                    <div className="space-y-4">
                      {(ast.education || []).map((edu, eduIdx) => (
                        <div
                          key={eduIdx}
                          className="bg-[#21201d] p-3.5 rounded-xl border border-[#383632] space-y-3"
                        >
                          <div className="flex items-center justify-between border-b border-[#302e2b] pb-2">
                            <div className="flex items-center space-x-2">
                              <GraduationCap className="w-3.5 h-3.5 text-[#81b64c]" />
                              <span className="font-extrabold text-white text-xs">
                                Degree #{eduIdx + 1}
                              </span>
                            </div>
                            <div className="flex items-center space-x-1">
                              <button
                                type="button"
                                disabled={eduIdx === 0}
                                onClick={() => handleMoveEducation(eduIdx, 'up')}
                                className="p-1 text-[#9e9c97] hover:text-white disabled:opacity-20"
                              >
                                <ArrowUp className="w-3 h-3" />
                              </button>
                              <button
                                type="button"
                                disabled={eduIdx === (ast.education || []).length - 1}
                                onClick={() => handleMoveEducation(eduIdx, 'down')}
                                className="p-1 text-[#9e9c97] hover:text-white disabled:opacity-20"
                              >
                                <ArrowDown className="w-3 h-3" />
                              </button>
                              <button
                                type="button"
                                onClick={() => handleDeleteEducation(eduIdx)}
                                className="p-1 text-[#ca3431] hover:text-red-400"
                              >
                                <Trash2 className="w-3 h-3" />
                              </button>
                            </div>
                          </div>

                          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                            <div>
                              <label className="block text-[10px] font-black uppercase text-[#9e9c97] mb-1">
                                Institution / University
                              </label>
                              <input
                                type="text"
                                value={edu.institution}
                                onChange={(e) =>
                                  handleUpdateEducation(eduIdx, 'institution', e.target.value)
                                }
                                placeholder="University Name"
                                className="input-box"
                              />
                            </div>
                            <div>
                              <label className="block text-[10px] font-black uppercase text-[#9e9c97] mb-1">
                                Degree & Major
                              </label>
                              <input
                                type="text"
                                value={edu.degree}
                                onChange={(e) =>
                                  handleUpdateEducation(eduIdx, 'degree', e.target.value)
                                }
                                placeholder="B.S. in Computer Science"
                                className="input-box"
                              />
                            </div>
                            <div>
                              <label className="block text-[10px] font-black uppercase text-[#9e9c97] mb-1">
                                Graduation Date / Expected
                              </label>
                              <input
                                type="text"
                                value={edu.grad_date || ''}
                                onChange={(e) =>
                                  handleUpdateEducation(eduIdx, 'grad_date', e.target.value)
                                }
                                placeholder="May 2024"
                                className="input-box"
                              />
                            </div>
                            <div>
                              <label className="block text-[10px] font-black uppercase text-[#9e9c97] mb-1">
                                CGPA / GPA (Optional)
                              </label>
                              <input
                                type="text"
                                value={edu.gpa || ''}
                                onChange={(e) =>
                                  handleUpdateEducation(eduIdx, 'gpa', e.target.value)
                                }
                                placeholder="3.85 / 4.00"
                                className="input-box"
                              />
                            </div>
                          </div>

                          {/* Academic Details / Honors */}
                          <div className="space-y-1.5 pt-1">
                            <label className="block text-[10px] font-black uppercase text-[#81b64c]">
                              Honors, Thesis, or Minor Details
                            </label>
                            {(edu.details || []).map((det, dIdx) => (
                              <div key={dIdx} className="flex items-center space-x-1.5">
                                <input
                                  type="text"
                                  value={det}
                                  onChange={(e) =>
                                    handleUpdateEduDetail(eduIdx, dIdx, e.target.value)
                                  }
                                  placeholder="Academic achievement / Thesis"
                                  className="input-box flex-1"
                                />
                                <button
                                  type="button"
                                  onClick={() => handleDeleteEduDetail(eduIdx, dIdx)}
                                  className="p-1.5 text-[#ca3431] hover:text-red-400"
                                >
                                  <Trash2 className="w-3.5 h-3.5" />
                                </button>
                              </div>
                            ))}
                            <button
                              type="button"
                              onClick={() => handleAddEduDetail(eduIdx)}
                              className="btn-chess-dark px-3 py-1.5 text-[11px] font-extrabold uppercase space-x-1"
                            >
                              <Plus className="w-3 h-3 text-[#81b64c]" />
                              <span>Add Detail / Thesis</span>
                            </button>
                          </div>
                        </div>
                      ))}

                      <button
                        type="button"
                        onClick={handleAddEducation}
                        className="btn-chess-green px-4 py-2 text-xs font-black uppercase space-x-1.5 w-full sm:w-auto"
                      >
                        <Plus className="w-4 h-4 stroke-[3]" />
                        <span>Add Education</span>
                      </button>
                    </div>
                  )}

                  {/* === PROJECTS SECTION === */}
                  {secKey === 'projects' && (
                    <div className="space-y-4">
                      {(ast.projects || []).map((proj, pIdx) => (
                        <div
                          key={pIdx}
                          className="bg-[#21201d] p-3.5 rounded-xl border border-[#383632] space-y-3"
                        >
                          <div className="flex items-center justify-between border-b border-[#302e2b] pb-2">
                            <div className="flex items-center space-x-2">
                              <FolderGit2 className="w-3.5 h-3.5 text-[#81b64c]" />
                              <span className="font-extrabold text-white text-xs">
                                Project #{pIdx + 1}
                              </span>
                            </div>
                            <div className="flex items-center space-x-1">
                              <button
                                type="button"
                                disabled={pIdx === 0}
                                onClick={() => handleMoveProject(pIdx, 'up')}
                                className="p-1 text-[#9e9c97] hover:text-white disabled:opacity-20"
                              >
                                <ArrowUp className="w-3 h-3" />
                              </button>
                              <button
                                type="button"
                                disabled={pIdx === (ast.projects || []).length - 1}
                                onClick={() => handleMoveProject(pIdx, 'down')}
                                className="p-1 text-[#9e9c97] hover:text-white disabled:opacity-20"
                              >
                                <ArrowDown className="w-3 h-3" />
                              </button>
                              <button
                                type="button"
                                onClick={() => handleDeleteProject(pIdx)}
                                className="p-1 text-[#ca3431] hover:text-red-400"
                              >
                                <Trash2 className="w-3 h-3" />
                              </button>
                            </div>
                          </div>

                          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                            <div>
                              <label className="block text-[10px] font-black uppercase text-[#9e9c97] mb-1">
                                Project Name
                              </label>
                              <input
                                type="text"
                                value={proj.name}
                                onChange={(e) =>
                                  handleUpdateProject(pIdx, 'name', e.target.value)
                                }
                                placeholder="Project Name"
                                className="input-box"
                              />
                            </div>
                            <div>
                              <label className="block text-[10px] font-black uppercase text-[#9e9c97] mb-1">
                                Technologies Used
                              </label>
                              <input
                                type="text"
                                value={proj.technologies}
                                onChange={(e) =>
                                  handleUpdateProject(pIdx, 'technologies', e.target.value)
                                }
                                placeholder="Python, LangChain, Qdrant"
                                className="input-box"
                              />
                            </div>
                            <div>
                              <label className="block text-[10px] font-black uppercase text-[#9e9c97] mb-1">
                                Date Range (Optional)
                              </label>
                              <input
                                type="text"
                                value={proj.date_range || ''}
                                onChange={(e) =>
                                  handleUpdateProject(pIdx, 'date_range', e.target.value)
                                }
                                placeholder="e.g. 2024"
                                className="input-box"
                              />
                            </div>
                            <div>
                              <div className="flex items-center justify-between mb-1">
                                <label className="block text-[10px] font-black uppercase text-[#9e9c97]">
                                  Repo / Live Link (Optional)
                                </label>
                                {proj.url && proj.url.trim() && (
                                  <a
                                    href={proj.url.trim().startsWith('http') ? proj.url.trim() : `https://${proj.url.trim()}`}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="text-[10px] text-[#81b64c] hover:underline flex items-center space-x-1 font-bold"
                                    title="Open link in new tab to test"
                                  >
                                    <span>Test Link</span>
                                    <ExternalLink className="w-2.5 h-2.5" />
                                  </a>
                                )}
                              </div>
                              <input
                                type="text"
                                value={proj.url || ''}
                                onChange={(e) =>
                                  handleUpdateProject(pIdx, 'url', e.target.value)
                                }
                                placeholder="github.com/user/project"
                                className="input-box"
                              />
                            </div>
                          </div>

                          {/* Bullets */}
                          <div className="space-y-2 pt-1">
                            <label className="block text-[10px] font-black uppercase text-[#81b64c]">
                              Bullet Points ({proj.bullets.length})
                            </label>
                            {proj.bullets.map((bullet, bIdx) => (
                              <div key={bIdx} className="flex items-start space-x-1.5">
                                <div className="flex flex-col space-y-0.5 pt-1.5">
                                  <button
                                    type="button"
                                    disabled={bIdx === 0}
                                    onClick={() => handleMoveProjBullet(pIdx, bIdx, 'up')}
                                    className="text-[#9e9c97] hover:text-white disabled:opacity-20"
                                  >
                                    <ArrowUp className="w-3 h-3" />
                                  </button>
                                  <button
                                    type="button"
                                    disabled={bIdx === proj.bullets.length - 1}
                                    onClick={() => handleMoveProjBullet(pIdx, bIdx, 'down')}
                                    className="text-[#9e9c97] hover:text-white disabled:opacity-20"
                                  >
                                    <ArrowDown className="w-3 h-3" />
                                  </button>
                                </div>
                                <textarea
                                  value={bullet}
                                  onChange={(e) =>
                                    handleUpdateProjBullet(pIdx, bIdx, e.target.value)
                                  }
                                  rows={2}
                                  className="textarea-box flex-1"
                                />
                                <button
                                  type="button"
                                  onClick={() => handleDeleteProjBullet(pIdx, bIdx)}
                                  className="p-1.5 text-[#ca3431] hover:text-red-400 mt-1"
                                >
                                  <Trash2 className="w-3.5 h-3.5" />
                                </button>
                              </div>
                            ))}

                            <button
                              type="button"
                              onClick={() => handleAddProjBullet(pIdx)}
                              className="btn-chess-dark px-3 py-1.5 text-[11px] font-extrabold uppercase space-x-1 mt-1"
                            >
                              <Plus className="w-3 h-3 text-[#81b64c]" />
                              <span>Add Bullet Point</span>
                            </button>
                          </div>
                        </div>
                      ))}

                      <button
                        type="button"
                        onClick={handleAddProject}
                        className="btn-chess-green px-4 py-2 text-xs font-black uppercase space-x-1.5 w-full sm:w-auto"
                      >
                        <Plus className="w-4 h-4 stroke-[3]" />
                        <span>Add Project</span>
                      </button>
                    </div>
                  )}

                  {/* === TECHNICAL SKILLS SECTION === */}
                  {secKey === 'skills' && (() => {
                    const skillCategories = getEffectiveCategories(ast.skills);
                    return (
                      <div className="space-y-4">
                        {/* Skill Categories */}
                        <div className="space-y-3">
                          <label className="block text-[10px] font-black uppercase text-[#81b64c]">
                            Categorized Skills
                          </label>

                          {skillCategories.map((cat, catIdx) => (
                            <div
                              key={catIdx}
                              className="bg-[#21201d] p-3 rounded-xl border border-[#383632] space-y-2"
                            >
                              <div className="flex items-center justify-between border-b border-[#302e2b] pb-1.5">
                                <span className="font-extrabold text-white text-xs">
                                  Category #{catIdx + 1}
                                </span>
                                <div className="flex items-center space-x-1">
                                  <button
                                    type="button"
                                    disabled={catIdx === 0}
                                    onClick={() => handleMoveSkillCategory(catIdx, 'up')}
                                    className="p-1 text-[#9e9c97] hover:text-white disabled:opacity-20"
                                  >
                                    <ArrowUp className="w-3 h-3" />
                                  </button>
                                  <button
                                    type="button"
                                    disabled={catIdx === skillCategories.length - 1}
                                    onClick={() => handleMoveSkillCategory(catIdx, 'down')}
                                    className="p-1 text-[#9e9c97] hover:text-white disabled:opacity-20"
                                  >
                                    <ArrowDown className="w-3 h-3" />
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => handleDeleteSkillCategory(catIdx)}
                                    className="p-1 text-[#ca3431] hover:text-red-400"
                                  >
                                    <Trash2 className="w-3 h-3" />
                                  </button>
                                </div>
                              </div>

                              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                                <div>
                                  <label className="block text-[10px] font-black uppercase text-[#9e9c97] mb-1">
                                    Category Label
                                  </label>
                                  <input
                                    type="text"
                                    value={cat.category_name}
                                    onChange={(e) =>
                                      handleUpdateSkillCategory(
                                        catIdx,
                                        'category_name',
                                        e.target.value
                                      )
                                    }
                                    placeholder="e.g. Programming Languages"
                                    className="input-box"
                                  />
                                </div>
                                <div className="sm:col-span-2">
                                  <label className="block text-[10px] font-black uppercase text-[#9e9c97] mb-1">
                                    Skills List (comma-separated)
                                  </label>
                                  <input
                                    type="text"
                                    value={cat.skills}
                                    onChange={(e) =>
                                      handleUpdateSkillCategory(catIdx, 'skills', e.target.value)
                                    }
                                    placeholder="Python, C++, SQL, PyTorch"
                                    className="input-box"
                                  />
                                </div>
                              </div>
                            </div>
                          ))}

                          <button
                            type="button"
                            onClick={handleAddSkillCategory}
                            className="btn-chess-dark px-3 py-1.5 text-[11px] font-extrabold uppercase space-x-1"
                          >
                            <Plus className="w-3 h-3 text-[#81b64c]" />
                            <span>Add Skill Category</span>
                          </button>
                        </div>

                        {/* Coursework */}
                        <div className="bg-[#21201d] p-3 rounded-xl border border-[#383632] space-y-1">
                          <label className="block text-[10px] font-black uppercase text-[#9e9c97]">
                            Relevant Coursework (Optional)
                          </label>
                          <input
                            type="text"
                            value={ast.skills?.coursework || ''}
                            onChange={(e) =>
                              onChange({
                                ...ast,
                                skills: { ...ast.skills, coursework: e.target.value || null },
                              })
                            }
                            placeholder="e.g. Data Structures, Machine Learning, Operating Systems"
                            className="input-box"
                          />
                        </div>
                      </div>
                    );
                  })()}

                  {/* === CERTIFICATIONS SECTION === */}
                  {secKey === 'certifications' && (
                    <div className="space-y-3">
                      {(ast.certifications || []).map((cert, cIdx) => (
                        <div
                          key={cIdx}
                          className="bg-[#21201d] p-3 rounded-xl border border-[#383632] flex items-center gap-2"
                        >
                          <div className="flex-1 grid grid-cols-1 sm:grid-cols-3 gap-2">
                            <div>
                              <label className="block text-[10px] font-black uppercase text-[#9e9c97] mb-1">
                                Certificate Name
                              </label>
                              <input
                                type="text"
                                value={cert.name}
                                onChange={(e) => handleUpdateCert(cIdx, 'name', e.target.value)}
                                placeholder="AWS Solutions Architect"
                                className="input-box"
                              />
                            </div>
                            <div>
                              <label className="block text-[10px] font-black uppercase text-[#9e9c97] mb-1">
                                Issuing Body
                              </label>
                              <input
                                type="text"
                                value={cert.issuer || ''}
                                onChange={(e) => handleUpdateCert(cIdx, 'issuer', e.target.value)}
                                placeholder="Amazon Web Services"
                                className="input-box"
                              />
                            </div>
                            <div>
                              <label className="block text-[10px] font-black uppercase text-[#9e9c97] mb-1">
                                Date / Year
                              </label>
                              <input
                                type="text"
                                value={cert.date || ''}
                                onChange={(e) => handleUpdateCert(cIdx, 'date', e.target.value)}
                                placeholder="2024"
                                className="input-box"
                              />
                            </div>
                          </div>
                          <button
                            type="button"
                            onClick={() => handleDeleteCert(cIdx)}
                            className="p-1.5 text-[#ca3431] hover:text-red-400 mt-3"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      ))}

                      <button
                        type="button"
                        onClick={handleAddCert}
                        className="btn-chess-green px-4 py-2 text-xs font-black uppercase space-x-1.5"
                      >
                        <Plus className="w-4 h-4 stroke-[3]" />
                        <span>Add Certification</span>
                      </button>
                    </div>
                  )}

                  {/* === PUBLICATIONS SECTION === */}
                  {secKey === 'publications' && (
                    <div className="space-y-3">
                      {(ast.publications || []).map((pub, pIdx) => (
                        <div key={pIdx} className="flex items-start space-x-1.5">
                          <textarea
                            value={pub}
                            onChange={(e) =>
                              handleUpdateStringItem('publications', pIdx, e.target.value)
                            }
                            rows={2}
                            placeholder="Full paper title, authors, conference / journal, year"
                            className="textarea-box flex-1"
                          />
                          <button
                            type="button"
                            onClick={() => handleDeleteStringItem('publications', pIdx)}
                            className="p-1.5 text-[#ca3431] hover:text-red-400 mt-1"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      ))}
                      <button
                        type="button"
                        onClick={() => handleAddStringItem('publications')}
                        className="btn-chess-green px-4 py-2 text-xs font-black uppercase space-x-1.5"
                      >
                        <Plus className="w-4 h-4 stroke-[3]" />
                        <span>Add Publication</span>
                      </button>
                    </div>
                  )}

                  {/* === AWARDS & ACHIEVEMENTS SECTION === */}
                  {secKey === 'awards' && (
                    <div className="space-y-3">
                      {(ast.awards || []).map((award, aIdx) => (
                        <div key={aIdx} className="flex items-start space-x-1.5">
                          <textarea
                            value={award}
                            onChange={(e) => handleUpdateStringItem('awards', aIdx, e.target.value)}
                            rows={2}
                            placeholder="Award title, issuing organization, year"
                            className="textarea-box flex-1"
                          />
                          <button
                            type="button"
                            onClick={() => handleDeleteStringItem('awards', aIdx)}
                            className="p-1.5 text-[#ca3431] hover:text-red-400 mt-1"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      ))}
                      <button
                        type="button"
                        onClick={() => handleAddStringItem('awards')}
                        className="btn-chess-green px-4 py-2 text-xs font-black uppercase space-x-1.5"
                      >
                        <Plus className="w-4 h-4 stroke-[3]" />
                        <span>Add Award</span>
                      </button>
                    </div>
                  )}

                  {/* === LEADERSHIP SECTION === */}
                  {secKey === 'leadership' && (
                    <div className="space-y-3">
                      {(ast.leadership || []).map((lead, lIdx) => (
                        <div key={lIdx} className="flex items-start space-x-1.5">
                          <textarea
                            value={lead}
                            onChange={(e) =>
                              handleUpdateStringItem('leadership', lIdx, e.target.value)
                            }
                            rows={2}
                            placeholder="Leadership position, organization, accomplishments"
                            className="textarea-box flex-1"
                          />
                          <button
                            type="button"
                            onClick={() => handleDeleteStringItem('leadership', lIdx)}
                            className="p-1.5 text-[#ca3431] hover:text-red-400 mt-1"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      ))}
                      <button
                        type="button"
                        onClick={() => handleAddStringItem('leadership')}
                        className="btn-chess-green px-4 py-2 text-xs font-black uppercase space-x-1.5"
                      >
                        <Plus className="w-4 h-4 stroke-[3]" />
                        <span>Add Leadership Entry</span>
                      </button>
                    </div>
                  )}

                  {/* === SUMMARY SECTION === */}
                  {secKey === 'summary' && (
                    <div className="space-y-2">
                      <textarea
                        value={ast.summary || ''}
                        onChange={(e) => onChange({ ...ast, summary: e.target.value })}
                        rows={3}
                        placeholder="Professional summary (recommended only for career changers or 10+ YoE candidates)"
                        className="textarea-box w-full"
                      />
                    </div>
                  )}

                  {/* === CUSTOM SECTION === */}
                  {ast.custom_sections && secKey in ast.custom_sections && (
                    <div className="space-y-3">
                      {(ast.custom_sections[secKey] || []).map((item, itmIdx) => (
                        <div key={itmIdx} className="flex items-start space-x-1.5">
                          <textarea
                            value={item}
                            onChange={(e) =>
                              handleUpdateCustomItem(secKey, itmIdx, e.target.value)
                            }
                            rows={2}
                            className="textarea-box flex-1"
                          />
                          <button
                            type="button"
                            onClick={() => handleDeleteCustomItem(secKey, itmIdx)}
                            className="p-1.5 text-[#ca3431] hover:text-red-400 mt-1"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      ))}
                      <button
                        type="button"
                        onClick={() => handleAddCustomItem(secKey)}
                        className="btn-chess-green px-4 py-2 text-xs font-black uppercase space-x-1.5"
                      >
                        <Plus className="w-4 h-4 stroke-[3]" />
                        <span>Add Item</span>
                      </button>
                    </div>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* 3. Add Section Menu */}
      <div className="chess-panel p-4 border border-dashed border-[#45423d] space-y-3">
        <div className="flex items-center justify-between">
          <span className="font-extrabold uppercase text-white tracking-wider text-xs flex items-center space-x-2">
            <Layers className="w-4 h-4 text-[#81b64c]" />
            <span>Add Additional Section</span>
          </span>
          <button
            type="button"
            onClick={() => setShowAddMenu(!showAddMenu)}
            className="btn-chess-dark px-3 py-1.5 text-xs uppercase"
          >
            {showAddMenu ? 'Close Menu' : '+ Add Section'}
          </button>
        </div>

        {showAddMenu && (
          <div className="space-y-3 pt-2">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              {[
                { key: 'experience', label: 'Work Experience' },
                { key: 'education', label: 'Education' },
                { key: 'projects', label: 'Projects' },
                { key: 'skills', label: 'Technical Skills' },
                { key: 'certifications', label: 'Certifications' },
                { key: 'publications', label: 'Publications' },
                { key: 'awards', label: 'Awards & Honors' },
                { key: 'leadership', label: 'Leadership' },
                { key: 'summary', label: 'Summary' },
              ].map(({ key, label }) => {
                const isAlreadyPresent = sectionOrder.includes(key);
                return (
                  <button
                    key={key}
                    type="button"
                    disabled={isAlreadyPresent}
                    onClick={() => addSection(key)}
                    className={`p-2.5 rounded-lg border text-left text-xs font-bold transition flex items-center justify-between ${
                      isAlreadyPresent
                        ? 'bg-[#1b1a17] border-[#2b2926] text-[#63615c] cursor-not-allowed'
                        : 'bg-[#21201d] border-[#383632] hover:border-[#81b64c] text-white hover:bg-[#282622]'
                    }`}
                  >
                    <span>{label}</span>
                    {isAlreadyPresent ? (
                      <span className="text-[10px] text-[#63615c]">Added</span>
                    ) : (
                      <Plus className="w-3.5 h-3.5 text-[#81b64c]" />
                    )}
                  </button>
                );
              })}
            </div>

            {/* Custom Section Creator */}
            <div className="pt-2 border-t border-[#383632] flex items-center space-x-2">
              <input
                type="text"
                value={newCustomSecName}
                onChange={(e) => setNewCustomSecName(e.target.value)}
                placeholder="Or create custom section name (e.g. Speaking, Patents)..."
                className="input-box flex-1"
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault();
                    addSection('custom');
                  }
                }}
              />
              <button
                type="button"
                onClick={() => addSection('custom')}
                disabled={!newCustomSecName.trim()}
                className="btn-chess-green px-4 py-2 text-xs uppercase disabled:opacity-30 flex-shrink-0"
              >
                Create Section
              </button>
            </div>
          </div>
        )}
      </div>

      {onRecompile && (
        <div className="pt-2 flex justify-end">
          <button
            type="button"
            disabled={isCompiling}
            onClick={onRecompile}
            className="btn-chess-green px-5 py-2.5 text-xs font-black uppercase space-x-2"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isCompiling ? 'animate-spin' : ''}`} />
            <span>{isCompiling ? 'Compiling PDF...' : 'Apply & Re-Render PDF'}</span>
          </button>
        </div>
      )}

      <style>{`
        .input-box {
          background-color: #161513;
          border: 1px solid #383632;
          color: #ffffff;
          border-radius: 8px;
          padding: 8px 12px;
          font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
          font-size: 11px;
          width: 100%;
          outline: none;
          transition: border-color 0.15s ease-in-out;
        }
        .input-box:focus {
          border-color: #81b64c;
        }
        .textarea-box {
          background-color: #161513;
          border: 1px solid #383632;
          color: #ffffff;
          border-radius: 8px;
          padding: 8px 12px;
          font-size: 11px;
          line-height: 1.45;
          width: 100%;
          outline: none;
          transition: border-color 0.15s ease-in-out;
          resize: vertical;
        }
        .textarea-box:focus {
          border-color: #81b64c;
        }
      `}</style>
    </div>
  );
};
