import { useCallback, useEffect, useRef, useState } from 'react';
import { getLanguage, t, tf } from '../i18n';
import {
  ChevronLeft, Check, Clock, Copy, FileText, House, FolderOpen, KeyRound,
  LoaderCircle, MailWarning, PackagePlus, Plus, RotateCcw, Share2, Sparkles, Trash2, TriangleAlert, Ruler,
} from 'lucide-react';
import UploadView from './UploadView';
import DesignForm from './DesignForm';
import { designKey } from '../design';
import Dashboard from './Dashboard';
import LinearView from './LinearView';
import ChatDrawer from './ChatDrawer';
import { EdgeBandingCard, QuoteCard } from './PlanTools';
import { OrderCard } from './OrderCard';
import { VendorCheckCard } from './VendorCheckCard';
import { HomeCard, HomeForm } from './HomeUnits';
import { WorkshopCard } from './WorkshopCard';
import JobsView from './JobsView';
import StaffJobs from './StaffJobs';
import { TeamCard } from './Team';
import BrandCard from './BrandCard';
import {
  aiAvailable, artifactDownloadUrl, askAssistant, createApiKey, createHome, leaveTeam, getClientJob, saveClientJob, updateHome, createProject, createProjectFromDescription, createProjectFromDesign, changeDesign, deleteAccount, deleteOffcut, deleteProject, updateProjectSettings, friendlyError, getProject,
  listApiKeys, listOffcuts, listProjects, rerunProject, resendVerification, revokeApiKey,
  saveProjectOffcuts, shareProject,
} from '../api';
import type { BoardPrice, DesignInput, SheetSize, HomeInfo, HomeUnitInput,
  FinalizeResult, ProcessConfig, ProcessResult, SaaSApiKey, SaaSApiKeyCreated,
  SaaSJob, SaaSOffcutList, SaaSProject, SaaSUser, PartOverrides, QuoteInput, QuoteTotals, AssistantProposal,
} from '../types';

interface Props {
  user: SaaSUser;
  onUser: (user: SaaSUser) => void;
  onSignOut: () => void;
}

type Stage = 'list' | 'new' | 'design' | 'home' | 'job' | 'dashboard' | 'linear';

const POLL_MS = 2500;
const ASSISTANT_SUGGESTIONS = [
  'Check this plan for problems',
  'Put tape on the front edge of every part',
  'Write a WhatsApp message for my customer',
  'How many sheets for 3 of these?',
];

function statusTag(status: string) {
  if (status === 'done') return <span className="tag tag-ok">{t('Ready')}</span>;
  if (status === 'failed') return <span className="tag tag-warn">{t('Failed')}</span>;
  if (status === 'processing') return <span className="tag tag-muted">{t('Processing…')}</span>;
  return <span className="tag tag-muted">{t('Queued')}</span>;
}

export default function ProjectsView({ user, onSignOut, onUser }: Props) {
  const staff = user.role === 'staff';
  const [stage, setStage] = useState<Stage>('list');
  const [projects, setProjects] = useState<SaaSProject[]>([]);
  const [active, setActive] = useState<{ id: number; name: string } | null>(null);
  const [result, setResult] = useState<ProcessResult | null>(null);
  const [finalized, setFinalized] = useState<FinalizeResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [quote, setQuote] = useState<QuoteInput | null>(null);
  const [orderVersion, setOrderVersion] = useState(0);
  const [savedOverrides, setSavedOverrides] = useState<PartOverrides>({});
  const [quoteTotals, setQuoteTotals] = useState<QuoteTotals | null>(null);
  const [boardPrices, setBoardPrices] = useState<BoardPrice[]>([]);
  const [home, setHome] = useState<HomeInfo | null>(null);
  /** The open plan's design as saved, and the copy being changed. */
  const [design, setDesign] = useState<DesignInput | null>(null);
  const [sheet, setSheet] = useState<SheetSize>({ w: 2440, h: 1220 });
  const [draft, setDraft] = useState<DesignInput | null>(null);
  const [checkedDraft, setCheckedDraft] = useState<string | null>(null);
  const [shareUrl, setShareUrl] = useState<string | null>(null);
  const [tab, setTab] = useState<'plans' | 'jobs'>('jobs');
  const [openJob, setOpenJob] = useState<number | null>(null);
  /** The room a new cutting plan was started from, so the plan can be put in it. */
  const roomForPlan = useRef<{ job: number; index: number; name: string } | null>(null);
  const backLabel = tab === 'jobs' && openJob !== null ? t('Back to the client job') : t(tab === 'jobs' ? 'Client jobs' : 'Cutting plans');
  const [loaded, setLoaded] = useState(false);
  const pollRef = useRef<number | null>(null);

  // --- AI: shown only when the server has it switched on --------------------
  const [aiOn, setAiOn] = useState(false);
  const [assistantOpen, setAssistantOpen] = useState(false);
  useEffect(() => { void aiAvailable().then(setAiOn); }, []);

  // --- M3: verification banner, share links, API keys ----------------------
  const [bannerDismissed, setBannerDismissed] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [keysOpen, setKeysOpen] = useState(false);
  const [apiKeys, setApiKeys] = useState<SaaSApiKey[]>([]);
  const [newKey, setNewKey] = useState<SaaSApiKeyCreated | null>(null);

  // --- M4: offcut shelf -----------------------------------------------------
  const [shelf, setShelf] = useState<SaaSOffcutList | null>(null);
  const [useOffcuts, setUseOffcuts] = useState(false);

  const refreshShelf = useCallback(async () => {
    try {
      const data = await listOffcuts();
      setShelf(data);
    } catch {
      setShelf(null); // shelf is optional — never block a project over it
    }
  }, []);

  const stopPolling = useCallback(() => {
    if (pollRef.current !== null) {
      window.clearInterval(pollRef.current);
      pollRef.current = null;
    }
  }, []);

  useEffect(() => stopPolling, [stopPolling]);

  const refreshList = useCallback(async () => {
    try {
      setProjects(await listProjects());
    } catch (err) {
      setError(friendlyError(err, 'Could not load your projects.'));
    } finally {
      setLoaded(true);
    }
  }, []);

  // Deferred a tick: the list loader sets state as soon as it starts.
  useEffect(() => {
    const id = window.setTimeout(() => void refreshList(), 0);
    return () => window.clearTimeout(id);
  }, [refreshList]);

  const openDashboard = useCallback((projectId: number, job: SaaSJob | null) => {
    void (async () => {
      const detail = await getProject(projectId);
      if (!detail.result) return;
      setActive({ id: detail.id, name: detail.name });
      setResult(detail.result);
      setQuote(detail.settings?.quote ?? null);
      setSavedOverrides(detail.settings?.overrides ?? {});
      setQuoteTotals(detail.quote_totals ?? null);
      setBoardPrices(detail.board_prices ?? []);
      setHome(detail.home ?? null);
      setDesign(detail.design ?? null);
      if (detail.sheet) setSheet(detail.sheet);
      setShareUrl(detail.share_url ?? null);
      setFinalized({
        gated: !!job?.gated,
        artifacts: (job?.artifacts ?? []).map((a) => ({
          name: a.name,
          url: artifactDownloadUrl(projectId, a.path),
        })),
        summary: detail.result,
      });
      setStage('dashboard');
      window.scrollTo({ top: 0 });
    })();
  }, []);

  const startPolling = useCallback((projectId: number) => {
    stopPolling();
    pollRef.current = window.setInterval(() => {
      void (async () => {
        try {
          const detail = await getProject(projectId);
          const job = detail.job;
          if (!job) return;
          if (job.status === 'done') {
            stopPolling();
            openDashboard(projectId, job);
          } else if (job.status === 'failed') {
            stopPolling();
            setError(job.error || 'Processing failed.');
            void refreshList();
            setStage('list');
          }
        } catch {
          /* transient network blips: keep polling */
        }
      })();
    }, POLL_MS);
  }, [openDashboard, refreshList, stopPolling]);

  const [designNotes, setDesignNotes] = useState<string[]>([]);

  /** Put a plan that was just made into the room it was started from. */
  const addToRoom = async (projectId: number) => {
    const room = roomForPlan.current;
    roomForPlan.current = null;
    if (!room) return;
    try {
      const job = await getClientJob(room.job);
      // The job was saved before leaving it, but it may have been changed in another tab since.
      if (job.data.rooms[room.index]?.name !== room.name) throw new Error('room moved');
      const rooms = job.data.rooms.map((r, i) => (i === room.index ? { ...r, units: [...r.units, { project_id: projectId, quantity: 1, label: '' }] } : r));
      await saveClientJob(room.job, job.name, { ...job.data, rooms });
    } catch {
      setNotice(t('Your cutting plan is ready, but it was not added to the room. Add it there yourself.'));
    }
  };

  const handleNewProject = (file: File, cfg: ProcessConfig) => {
    setDesignNotes([]);
    setBusy(t('Uploading your design…'));
    setError(null);
    void (async () => {
      try {
        const project = await createProject(file, file.name.replace(/\.[^.]+$/, ''), { ...cfg }, useOffcuts);
        setUseOffcuts(false); // the shelf claim happens on the server for this project only
        await addToRoom(project.id);
        setActive({ id: project.id, name: project.name });
        setStage('job');
        startPolling(project.id);
      } catch (err) {
        setError(friendlyError(err, 'We could not process that file. Try again.'));
        setStage('list');
      } finally {
        setBusy(null);
      }
    })();
  };

  const handleHome = (homeId: number | null, name: string, units: HomeUnitInput[]) => {
    setBusy(t('Planning the units together…'));
    setError(null);
    setDesignNotes([]);
    void (async () => {
      try {
        const project = homeId === null ? await createHome(name, units) : { id: homeId, name: active?.name ?? '' };
        if (homeId !== null) await updateHome(homeId, units);
        setActive({ id: project.id, name: project.name });
        setResult(null);
        setFinalized(null);
        setStage('job');
        startPolling(project.id);
      } catch (err) {
        setError(friendlyError(err, 'Could not plan these units together. Try again.'));
      } finally {
        setBusy(null);
      }
    })();
  };

  const handleDescribeProject = (description: string, cfg: ProcessConfig) => {
    setBusy(t('Working out the parts from your description…'));
    setError(null);
    void (async () => {
      try {
        const { project, notes } = await createProjectFromDescription(description, { ...cfg }, useOffcuts);
        setUseOffcuts(false);
        await addToRoom(project.id);
        setDesignNotes(notes);
        setActive({ id: project.id, name: project.name });
        setStage('job');
        startPolling(project.id);
      } catch (err) {
        // Stay on the form so the description can be corrected.
        setError(friendlyError(err, 'We could not turn that description into parts. Give the height, width and depth in mm.'));
      } finally {
        setBusy(null);
      }
    })();
  };

  const handleDesign = (made: DesignInput, cfg: ProcessConfig) => {
    setBusy(t('Saving your design…'));
    setError(null);
    void (async () => {
      try {
        const { project, notes } = await createProjectFromDesign(made, cfg, useOffcuts);
        setUseOffcuts(false);
        await addToRoom(project.id);
        setDesignNotes(notes);
        setActive({ id: project.id, name: project.name });
        setStage('job');
        startPolling(project.id);
      } catch (err) {
        setError(friendlyError(err, t('We could not save this design. Try again.')));
      } finally {
        setBusy(null);
      }
    })();
  };

  const handleChangeDesign = () => {
    if (!active || !draft) return;
    setBusy(t('Saving your design…'));
    setError(null);
    void (async () => {
      try {
        const { notes } = await changeDesign(active.id, draft);
        setDesignNotes(notes);
        setResult(null);
        setFinalized(null);
        setStage('job');
        startPolling(active.id);
      } catch (err) {
        setError(friendlyError(err, t('We could not save this design. Try again.')));
      } finally {
        setBusy(null);
      }
    })();
  };

  const handleApplyBanding = (overrides: PartOverrides) => {
    if (!active) return;
    setBusy(t('Updating the cutting plan…'));
    setError(null);
    void (async () => {
      try {
        const r = await updateProjectSettings(active.id, { overrides });
        if (r.rerun) {
          setResult(null);
          setFinalized(null);
          setStage('job');
          startPolling(active.id);
        }
      } catch (err) {
        setError(friendlyError(err, 'Could not save the part settings. Try again.'));
      } finally {
        setBusy(null);
      }
    })();
  };

  const handleSaveQuote = (next: QuoteInput | null, prices?: Record<string, number | null>) => {
    if (!active) return;
    setBusy(t('Saving the quote…'));
    setError(null);
    void (async () => {
      try {
        const r = await updateProjectSettings(active.id, { quote: next, ...(prices ? { board_prices: prices } : {}) });
        setQuote(r.project.settings?.quote ?? null);
        setQuoteTotals(r.project.quote_totals ?? null);
        if (prices && r.project.result) {
          // Only the money changes: the same plan, with new sheet prices in it.
          const { sheets, material_summary } = r.project.result;
          setResult(current => (current ? { ...current, sheets, material_summary } : current));
          setBoardPrices(r.project.board_prices ?? []);
        }
      } catch (err) {
        setError(friendlyError(err, 'Could not save the quote. Check the amounts and try again.'));
      } finally {
        setBusy(null);
      }
    })();
  };

  const handleApplyProposal = (proposal: AssistantProposal) => {
    if (proposal.type === 'overrides') {
      setAssistantOpen(false); // the plan is made again, so this screen is replaced
      handleApplyBanding(proposal.overrides);
    } else {
      handleSaveQuote(proposal.quote);
    }
  };

  const handleDelete = (project: SaaSProject) => {
    if (!window.confirm(tf('Delete "{name}"? Its files and share link are removed for good. This cannot be undone.', { name: project.name }))) return;
    setError(null);
    void (async () => {
      try {
        await deleteProject(project.id);
        await refreshList();
      } catch (err) {
        setError(friendlyError(err, 'Could not delete the project. Try again.'));
      }
    })();
  };

  const handleDeleteAccount = (password: string) => {
    setError(null);
    void (async () => {
      try {
        await deleteAccount(password);
        onSignOut();
      } catch (err) {
        setError(friendlyError(err, 'Could not delete the account. Check your password and try again.'));
      }
    })();
  };

  const handleRerun = (projectId: number) => {
    setBusy(t('Queuing a fresh run…'));
    setError(null);
    void (async () => {
      try {
        await rerunProject(projectId);
        setActive({ id: projectId, name: active?.name ?? 'Project' });
        setResult(null);
        setFinalized(null);
        setStage('job');
        startPolling(projectId);
      } catch (err) {
        setError(friendlyError(err, 'Could not start a new run.'));
      } finally {
        setBusy(null);
      }
    })();
  };

  const backToList = () => {
    stopPolling();
    setStage('list');
    setAssistantOpen(false);
    setActive(null);
    setResult(null);
    setFinalized(null);
    void refreshList();
  };

  const handleResendVerification = async () => {
    setBusy(t('Sending the verification email…'));
    setError(null);
    try {
      const r = await resendVerification();
      setNotice(r.verified
        ? 'Your email is already verified.'
        : 'Verification email sent — check your inbox (and spam).');
    } catch (err) {
      setError(friendlyError(err, 'Could not send the email right now — try again later.'));
    } finally {
      setBusy(null);
    }
  };

  const handleShare = async (projectId: number) => {
    setError(null);
    try {
      const { share_url, has_quote } = await shareProject(projectId);
      const full = `${window.location.origin}${share_url}`;
      try {
        await navigator.clipboard.writeText(full);
        setNotice(`Link for your client copied: ${full}${has_quote ? '' : '. No quote is saved yet, so it shows no price.'}`);
      } catch {
        setNotice(`Anyone with this link can view the plan: ${full}`);
      }
    } catch (err) {
      setError(friendlyError(err, 'Could not create the share link.'));
    }
  };

  const refreshKeys = useCallback(async () => {
    try {
      setApiKeys(await listApiKeys());
    } catch {
      /* banner-level error already covers auth problems */
    }
  }, []);


  const handleCreateKey = async () => {
    setBusy(t('Creating API key…'));
    setError(null);
    try {
      const key = await createApiKey(`Key ${apiKeys.length + 1}`);
      setNewKey(key);
      await refreshKeys();
    } catch (err) {
      setError(friendlyError(err, 'Could not create the API key.'));
    } finally {
      setBusy(null);
    }
  };

  const handleRevokeKey = async (id: number) => {
    setError(null);
    try {
      await revokeApiKey(id);
      if (newKey?.id === id) setNewKey(null);
      await refreshKeys();
    } catch (err) {
      setError(friendlyError(err, 'Could not revoke the key.'));
    }
  };

  // --- M4: offcut shelf actions --------------------------------------------

  const startNewProject = (room: { job: number; index: number; name: string } | null = null) => {
    roomForPlan.current = room;
    setError(null);
    setUseOffcuts(false);
    setStage('new');
    void refreshShelf();
  };

  const handleSaveOffcuts = async (projectId: number) => {
    setError(null);
    try {
      const saved = await saveProjectOffcuts(projectId);
      setNotice(saved > 0
        ? `Saved ${saved} leftover ${saved === 1 ? 'piece' : 'pieces'} to your offcut shelf.`
        : 'No reusable leftovers big enough to save on this one.');
      await refreshShelf();
    } catch (err) {
      setError(friendlyError(err, 'Could not save the offcuts.'));
    }
  };

  const handleDeleteOffcut = async (id: number) => {
    setError(null);
    try {
      await deleteOffcut(id);
      await refreshShelf();
    } catch (err) {
      setError(friendlyError(err, 'Could not discard that piece.'));
    }
  };

  if (stage === 'new') {
    return (
      <main className="page">
        <button type="button" className="btn btn-ghost back" onClick={backToList}>
          <ChevronLeft size={20} /> {backLabel}
        </button>
        <UploadView
          onUploadFile={handleNewProject}
          onDescribe={handleDescribeProject}
          onDesign={handleDesign}
          error={error}
          busy={!!busy}
          offcutShelf={shelf && shelf.count > 0 ? { count: shelf.count, totalAreaM2: shelf.total_area_m2 } : undefined}
          useOffcuts={useOffcuts}
          onUseOffcutsChange={setUseOffcuts}
          hidePrice={staff}
          aiEnabled={aiOn}
        />
        {busy && (
          <div className="overlay" role="alertdialog" aria-live="assertive" aria-label={busy}>
            <div className="busy">
              <LoaderCircle size={40} className="spinner" />
              <h2 style={{ marginTop: 12 }}>{busy}</h2>
            </div>
          </div>
        )}
      </main>
    );
  }

  if (stage === 'design' && draft && active) {
    return (
      <main className="page page-narrow">
        <button type="button" className="btn btn-ghost back" onClick={() => { setError(null); setStage('dashboard'); }}>
          <ChevronLeft size={20} /> {t('Back to the cutting plan')}
        </button>
        <div className="page-head">
          <h1>{t('Change the design')}</h1>
          <p className="lead">{active.name}</p>
        </div>
        <div className="stack">
          <DesignForm value={draft} sheet={sheet} aiEnabled={aiOn} onChange={setDraft} onChecked={setCheckedDraft} />
          <p className="small muted">{t('The cutting plan is made again with the new sizes. Check your quote afterwards: labour, hardware and front areas stay as you typed them.')}</p>
          {error && <div className="notice notice-danger" role="alert"><TriangleAlert size={20} /><div>{error}</div></div>}
        </div>
        <div className="actionbar">
          <div className="actionbar-inner">
            <button type="button" className="btn btn-primary btn-lg" onClick={handleChangeDesign}
              disabled={!!busy || checkedDraft !== designKey(draft, sheet) || (!!design && designKey(draft, sheet) === designKey(design, sheet))}>
              {busy ? <LoaderCircle size={20} className="spinner" /> : <Check size={20} />} {t('Make the plan again')}
            </button>
          </div>
        </div>
      </main>
    );
  }

  if (stage === 'job') {
    return (
      <main className="page page-narrow">
        <button type="button" className="btn btn-ghost back" onClick={backToList}>
          <ChevronLeft size={20} /> {backLabel}
        </button>
        <section className="card" style={{ textAlign: 'center', padding: '48px 24px' }}>
          <LoaderCircle size={44} className="spinner" style={{ color: 'var(--primary)' }} />
          <h2 style={{ marginTop: 16 }}>{t('Making the cutting plan…')}</h2>
          <p className="muted">{active?.name}</p>
          <p className="muted small" style={{ marginTop: 8 }}>
            Finding parts, nesting sheets, writing DXF and G-code.
            You can leave this page — the plan will be in your projects when it is ready.
          </p>
        </section>
      </main>
    );
  }

  if (stage === 'dashboard' && result && active) {
    return (
      <main className="page">
        <button type="button" className="btn btn-ghost back" onClick={backToList}>
          <ChevronLeft size={20} /> {backLabel}
        </button>
        <Dashboard
          result={result}
          finalized={finalized}
          designNotes={designNotes}
          onChangeDesign={design ? () => { setError(null); setDraft(design); setCheckedDraft(null); setStage('design'); window.scrollTo({ top: 0 }); } : undefined}
          boardsPriced={staff || (boardPrices.length > 0 && boardPrices.every(b => b.priced))}
          tools={finalized?.gated ? undefined : (
            <>
              {home && <HomeCard home={home} projects={projects} busy={!!busy} onChange={units => handleHome(active.id, '', units)} />}
              <EdgeBandingCard key={`band-${active.id}`} result={result} saved={savedOverrides} onApply={handleApplyBanding} busy={!!busy} />
              <OrderCard key={`order-${active.id}`} projectId={active.id} projectName={active.name} result={result} onSaved={() => setOrderVersion(v => v + 1)} />
              {!staff && <VendorCheckCard key={`vendor-${active.id}`} projectId={active.id} result={result} orderVersion={orderVersion} />}
              {!staff && <QuoteCard key={`quote-${active.id}-${JSON.stringify(quote)}`} result={result} saved={quote} totals={quoteTotals} boardPrices={boardPrices} onSave={handleSaveQuote} busy={!!busy} projectId={active.id} projectName={active.name} shareUrl={shareUrl} onShareUrl={setShareUrl} />}
              <WorkshopCard key={`workshop-${active.id}`} projectId={active.id} result={result} orderVersion={orderVersion} canTurnOff={!staff} />
              {!staff && <BrandCard />}
            </>
          )}
          onForce={() => handleRerun(active.id)}
          error={error}
        />
        {aiOn && !staff && !finalized?.gated && !assistantOpen && (
          <button type="button" className="fab no-print" onClick={() => setAssistantOpen(true)}>
            <Sparkles size={20} /> {t('Ask AI')}
          </button>
        )}
        {assistantOpen && (
          <>
            <div className="overlay" style={{ zIndex: 65 }} onClick={() => setAssistantOpen(false)} />
            <ChatDrawer
              key={`chat-${active.id}`}
              ask={(question, history) => askAssistant(active.id, question, history, getLanguage())}
              onApply={handleApplyProposal}
              suggestions={ASSISTANT_SUGGESTIONS}
              onClose={() => setAssistantOpen(false)}
            />
          </>
        )}
      </main>
    );
  }

  if (stage === 'home') {
    return (
      <main className="page page-narrow">
        <button type="button" className="btn btn-ghost back" onClick={backToList}>
          <ChevronLeft size={20} /> {backLabel}
        </button>
        <section className="card">
          <h1>{t('Whole home')}</h1>
          {error && <div className="notice notice-danger" role="alert"><TriangleAlert size={20} /> {error}</div>}
          <HomeForm projects={projects} busy={!!busy} onSubmit={(name, units) => handleHome(null, name, units)} onCancel={backToList} />
        </section>
      </main>
    );
  }

  if (stage === 'linear') return <LinearView onBack={backToList} />;

  // ---- list ----
  return (
    <main className="page">
      <div className="page-head row">
        <div>
          <h1>{t(tab === 'jobs' ? 'Your clients' : 'Your cutting plans')}</h1>
        </div>
        <div className="spacer" />
        {tab === 'plans' && <button type="button" className="btn" onClick={() => setStage('linear')}>
          <Ruler size={18} /> {t('Cut lengths')}
        </button>}
        {tab === 'plans' && projects.some(p => !p.is_home && p.job?.status === 'done') && (
          <button type="button" className="btn" onClick={() => { setError(null); setStage('home'); }}>
            <House size={18} /> {t('Whole home')}
          </button>
        )}
        {tab === 'plans' && <button type="button" className="btn btn-primary" onClick={() => startNewProject()}>
          <Plus size={18} /> {t('New cutting plan')}
        </button>}
      </div>

      {error && <div className="notice notice-danger"><TriangleAlert size={20} /> {error}</div>}
      {notice && (
        <div className="notice notice-info" role="status">
          <Check size={20} /> <span className="share-notice-text">{notice}</span>
          <button type="button" className="linklike" onClick={() => setNotice(null)}>{t('Dismiss')}</button>
        </div>
      )}
      {!user.email_verified && !bannerDismissed && (
        <div className="notice notice-warn">
          <MailWarning size={20} />
          <span>
            Verify your email so you can recover your account.
            We sent a link to <strong>{user.email}</strong>.
          </span>
          <button type="button" className="linklike" onClick={handleResendVerification} disabled={!!busy}>
            {t('Resend email')}
          </button>
          <button type="button" className="linklike muted" onClick={() => setBannerDismissed(true)}>
            {t('Dismiss')}
          </button>
        </div>
      )}

      <div className="tabs" role="group" aria-label={t('What to show')}>
        <button type="button" className="tab" aria-pressed={tab === 'jobs'} onClick={() => setTab('jobs')}>{t('Client jobs')}</button>
        <button type="button" className="tab" aria-pressed={tab === 'plans'} onClick={() => { setTab('plans'); void refreshList(); }}>{t('Cutting plans')}{projects.length > 0 && <span className="tab-count">{projects.length}</span>}</button>
      </div>

      {tab === 'jobs' ? (
        <>
          {staff
            ? <StaffJobs projects={projects} openId={openJob} onOpenIdChange={setOpenJob} onOpenProject={p => openDashboard(p.id, p.job)} />
            : <JobsView projects={projects} openId={openJob} onOpenIdChange={setOpenJob} onOpenProject={p => openDashboard(p.id, p.job)} onNewPlan={startNewProject} />}
          {!staff && openJob === null && <BrandCard />}
          {user.role === 'owner' && openJob === null && <TeamCard />}
        </>
      ) : projects.length === 0 && loaded ? (
        <section className="card" style={{ textAlign: 'center', padding: '48px 24px' }}>
          <FolderOpen size={40} style={{ color: 'var(--muted-foreground)' }} />
          <h2 style={{ marginTop: 12 }}>{t('No cutting plans yet')}</h2>
          <p className="muted">{t('Upload a 3D model to get your first cutting plan.')}</p>
          <button type="button" className="btn btn-primary btn-lg" style={{ marginTop: 16 }}
                  onClick={() => startNewProject()}>
            <Plus size={18} /> {t('New cutting plan')}
          </button>
        </section>
      ) : projects.length === 0 ? (
        <div className="row" style={{ justifyContent: 'center', padding: '40px 0' }}>
          <LoaderCircle size={28} className="spinner" style={{ color: 'var(--primary)' }} />
        </div>
      ) : (
        <div className="row-list">
          {projects.map((p) => (
            <section key={p.id} className="card card-flat project-row">
              <div className="row">
                <div>
                  <strong>{p.name}</strong>
                  <p className="muted small">
                    {p.is_home ? <House size={13} /> : <FileText size={13} />} {p.original_filename}
                    {p.created_at && (
                      <><Clock size={13} /> {new Date(p.created_at).toLocaleDateString()}</>
                    )}
                  </p>
                </div>
                <div className="spacer" />
                {statusTag(p.job?.status ?? 'queued')}
                {p.job?.status === 'done' && (
                  <>
                    {!staff && <button type="button" className="btn" onClick={() => handleShare(p.id)} aria-label={t('Copy share link')}>
                      <Share2 size={16} /> {t('Share')}
                    </button>}
                    <button type="button" className="btn" onClick={() => handleSaveOffcuts(p.id)} aria-label={t('Save reusable offcuts')}>
                      <PackagePlus size={16} /> {t('Save offcuts')}
                    </button>
                    <button type="button" className="btn" onClick={() => openDashboard(p.id, p.job)}>
                      {t('Open plan')}
                    </button>
                  </>
                )}
                {(p.job?.status === 'done' || p.job?.status === 'failed') && (
                  <button type="button" className="btn btn-ghost btn-icon" onClick={() => handleRerun(p.id)} aria-label={t('Run again')}>
                    <RotateCcw size={16} />
                  </button>
                )}
                {!staff && (p.job?.status === 'done' || p.job?.status === 'failed') && (
                  <button type="button" className="btn btn-ghost btn-icon" onClick={() => handleDelete(p)} aria-label={t('Delete project')} title={t('Delete project')}>
                    <Trash2 size={16} />
                  </button>
                )}
              </div>
              {p.job?.status === 'failed' && p.job.error && (
                <p className="muted small" style={{ color: 'var(--warn)', marginTop: 8 }}>{p.job.error}</p>
              )}
            </section>
          ))}
        </div>
      )}

      {/* ---- Offcut shelf (M4: leftovers from one plan become the next one's free stock) ---- */}
      {tab === 'plans' && shelf && shelf.count > 0 && (
        <section className="card keys-panel">
          <div className="row">
            <PackagePlus size={20} style={{ color: 'var(--muted-foreground)' }} />
            <h2 style={{ margin: 0 }}>{t('Offcut shelf')}</h2>
            <span className="muted small">
              {shelf.count} {shelf.count === 1 ? 'piece' : 'pieces'} · {shelf.total_area_m2.toFixed(2)} m² — reused free when you tick “Use my offcut shelf”
            </span>
            <div className="spacer" />
          </div>
          <table className="keys-table">
            <thead>
              <tr><th>{t('Size')}</th><th>{t('Thickness')}</th><th>{t('Area')}</th><th /></tr>
            </thead>
            <tbody>
              {shelf.offcuts.map((o) => (
                <tr key={o.id}>
                  <td>{Math.round(o.length)} × {Math.round(o.width)} mm</td>
                  <td>{o.thickness} mm</td>
                  <td>{o.area_m2.toFixed(2)} m²</td>
                  <td>
                    {!staff && <button type="button" className="btn" onClick={() => handleDeleteOffcut(o.id)} aria-label={t('Discard offcut')}>
                      <Trash2 size={16} /> {t('Discard')}
                    </button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {/* ---- API keys (programmatic access for CNC shops) ---- */}
      {tab === 'plans' && !staff && <section className="card keys-panel">
        <div className="row">
          <KeyRound size={20} style={{ color: 'var(--muted-foreground)' }} />
          <h2 style={{ margin: 0 }}>{t('API keys')}</h2>
          <span className="muted small">{t('Let your CNC software pull plans on its own')}</span>
          <div className="spacer" />
          <button type="button" className="btn" onClick={() => { const next = !keysOpen; setKeysOpen(next); if (next) void refreshKeys(); }}>
            {keysOpen ? 'Hide' : 'Manage'}
          </button>
        </div>
        {keysOpen && (
          <div className="stack" style={{ marginTop: 16 }}>
            {newKey && (
              <div className="notice notice-warn key-reveal">
                <div>
                  <strong>{t('Copy your new key now — it will not be shown again:')}</strong>
                  <code className="key-code">{newKey.key}</code>
                </div>
                <button
                  type="button"
                  className="btn"
                  onClick={async () => {
                    try { await navigator.clipboard.writeText(newKey.key); setNotice('API key copied to clipboard.'); } catch { /* clipboard blocked */ }
                  }}
                >
                  <Copy size={16} /> {t('Copy')}
                </button>
              </div>
            )}
            {apiKeys.length === 0 && !newKey ? (
              <p className="muted small">{t('No keys yet. A key lets scripts and CNC software call the CutList API without your password.')}</p>
            ) : (
              <table className="keys-table">
                <thead>
                  <tr><th>{t('Name')}</th><th>{t('Key')}</th><th>{t('Created')}</th><th>{t('Last used')}</th><th /></tr>
                </thead>
                <tbody>
                  {apiKeys.map((k) => (
                    <tr key={k.id}>
                      <td>{k.name}</td>
                      <td><code>{k.key_prefix}…</code></td>
                      <td>{k.created_at ? new Date(k.created_at).toLocaleDateString() : '—'}</td>
                      <td>{k.last_used_at ? new Date(k.last_used_at).toLocaleDateString() : 'Never'}</td>
                      <td>
                        <button type="button" className="btn" onClick={() => handleRevokeKey(k.id)} aria-label={`Revoke ${k.name}`}>
                          <Trash2 size={16} /> {t('Revoke')}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            <button type="button" className="btn btn-primary" onClick={handleCreateKey} disabled={!!busy} style={{ alignSelf: 'flex-start' }}>
              <Plus size={18} /> {t('Create API key')}
            </button>
          </div>
        )}
      </section>}

      {/* ---- Account: the user's data is theirs to remove ---- */}
      <section className="card keys-panel">
        <details className="more">
          <summary>{t('Account')}</summary>
          <div className="stack" style={{ marginTop: 8 }}>
            <p className="small">{user.firm ? tf('{firm} · signed in as {email}', { firm: user.firm, email: user.email }) : tf('Signed in as {email}', { email: user.email })}</p>
            {user.firm && (
              <button
                type="button" className="btn" style={{ alignSelf: 'flex-start' }}
                onClick={() => { if (window.confirm(tf('Leave {firm}? You lose access to its work at once.', { firm: user.firm ?? '' }))) void leaveTeam().then(onUser).catch(err => setError(friendlyError(err, 'Could not leave the team. Try again.'))); }}
              >{tf('Leave {firm}', { firm: user.firm })}</button>
            )}
            <p className="small muted">
              {user.firm ? t('Deleting your account ends your access. The work you did stays with the firm.') : t('Deleting your account removes every project, file, share link, API key and saved offcut. It cannot be undone.')}
            </p>
            <form
              className="row"
              onSubmit={(e) => {
                e.preventDefault();
                const password = String(new FormData(e.currentTarget).get('password') || '');
                if (password && window.confirm(t('Delete your account and all your data for good?'))) handleDeleteAccount(password);
              }}
            >
              <input
                name="password" type="password" className="input" required autoComplete="current-password"
                placeholder={t('Your password')} aria-label={t('Your password')} style={{ maxWidth: 260 }}
              />
              <button type="submit" className="btn btn-danger"><Trash2 size={16} /> {t('Delete my account')}</button>
            </form>
          </div>
        </details>
        <p className="small muted" style={{ marginTop: 10 }}>
          <a href="/terms.html" target="_blank" rel="noopener">{t('Terms')}</a>
          {' · '}
          <a href="/privacy.html" target="_blank" rel="noopener">{t('Privacy Policy')}</a>
        </p>
      </section>
    </main>
  );
}
