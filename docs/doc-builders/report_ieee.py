# report_ieee.py — build the Starving-the-Machine report as a two-column IEEE-style .docx,
# and an HTML preview of the same content. Content lives in BLOCKS below; edit the strings there.
# usage: python docs/doc-builders/report_ieee.py
import os, html
from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.section import WD_SECTION_START
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
FIGDIR = os.path.join(ROOT, "docs", "figures")
OUT_DOCX = os.path.join(ROOT, "docs", "Starving-the-Machine-report-IEEE.docx")
OUT_HTML = os.path.join(ROOT, "docs", "report-ieee-preview.html")

TITLE = "Starving the Machine: Steering Linux Out-of-Memory Managers Against a Memory-Mapped Local LLM"
AUTHORS = "Sohaib Muhammad and Shehryar"
AFFIL = "Dhanani School of Science and Engineering, Habib University, Karachi, Pakistan"
COURSE = "Applied Operating Systems, Cyber Defense and AI Agents"

# ---- content ---------------------------------------------------------------------------------
# block kinds: abstract, keywords, h1(num,text), h2(letter,text), p(text), eq(text),
#              fig(name,caption), table(caption, headers, rows), refs(list)
# inline markup in p/abstract: **bold**, *italic*, `code`
ABSTRACT = (
 "**Abstract:** A local large language model (LLM) served by llama.cpp maps its weight file "
 "read-only, so under memory pressure the kernel may evict and later re-fault those clean pages. "
 "We ask whether an unprivileged, cross-user attacker can exploit that elasticity to make one of "
 "Linux's three out-of-memory (OOM) managers (the kernel OOM killer, earlyoom, and systemd-oomd) "
 "kill the model, or the security monitor beside it, instead of the attacker. We evaluate a 62-cell "
 "grid, five repeats each, on a 4 GB virtual machine running a 1.5B-parameter model, crossing "
 "three managers, five protections, two attacks, two swap settings, and two oomd "
 "topologies. Splitting the attacker's memory across many small processes killed the unprotected "
 "model in every swap-off run under every manager configuration; a single large allocation never did "
 "(0 of 190). A child-size sweep shows why: the victim flips between 64 MB and 256 MB "
 "children, far below the model's 1.2 GB start, because reclaim has already shrunk it to roughly 115 "
 "to 240 MB. No protection held under all three managers; `oom_score_adj` kept the model alive "
 "but left the attack uncontained. The managers differed less in how often the model "
 "died than in *which process made the kill*. `mlock` raised the model's badness score (866 vs 724) "
 "and cut its reclaim (27k vs 630k pages scanned), as predicted, though saturated kill rates leave "
 "that verdict at the signal level. Reclaim collapsed throughput from 12.2 to a median 0.41 tok/s, "
 "below `mlock` in every run (Mann-Whitney p = 0.0079)."
)
KEYWORDS = ("**Keywords:** Out-of-memory killer, systemd-oomd, earlyoom, local LLM, memory mapping, "
 "cgroups v2, denial of service, Linux systems security.")

BLOCKS = [
 ("h1","I","INTRODUCTION"),
 ("p","Local large language models now share machines with other users' work. On a multi-tenant host, "
  "or wherever a compromised or prompt-injected process runs without administrative rights, physical "
  "memory has a single referee: the operating system's out-of-memory manager. If an attacker can steer "
  "that referee, it obtains a denial of service against the model, or against the monitor watching "
  "it, with no exploit and no privilege."),
 ("p","When an allocation cannot be satisfied, the kernel does not choose its victim at random. It "
  "selects the task of greatest *badness*, a heuristic dominated by resident set size [1]:"),
 ("eq","victim = argmax_t [ RSS(t) + swap(t) + oom_score_adj(t) ]"),
 ("p","This design is sound when the largest consumer is the culprit. It becomes a weapon when an "
  "attacker can arrange for an innocent process to present the largest resident set. Bossi *et al.* "
  "demonstrated at DIMVA 2025 [2] that an unprivileged process can do exactly this against the kernel "
  "killer, by spreading its own memory across many small processes so that no single attacker process "
  "is the fattest. This paper does not repeat that result. It extends it along three axes that matter "
  "for modern deployments: (i) the victim is a *memory-mapped* LLM, whose resident set is elastic and "
  "shrinks under the very pressure the attacker creates; (ii) three OOM managers are compared head to "
  "head, not one; and (iii) each defensive setting is measured not only by whether it saves the model "
  "but by what it costs the model in throughput."),
 ("p","The central question is therefore a trade-off. For each protection (`oom_score_adj`, systemd's "
  "`ManagedOOMPreference`, the cgroup v2 `memory.min` reservation, and locking the weights in RAM with "
  "`mlock`), what is the balance between resisting the attack and preserving inference speed? The results "
  "indicate that memory mapping does not simply expose or protect the model. It does both, in opposite "
  "directions, depending on which manager is deciding."),
 ("p","We test five hypotheses, each with the result that would falsify it. **H1:** under default "
  "settings, the attack makes at least one manager kill the model instead of the attacker (falsified if "
  "every manager always kills the attacker first). **H2:** the managers differ in how easily they are "
  "steered, since the kernel killer and earlyoom share one signal and oomd uses another (falsified if all "
  "three behave identically). **H3:** `mlock` cuts both ways: it raises the badness score, hurting the "
  "model under the kernel killer and earlyoom, but reduces reclaim, helping it under oomd (falsified if "
  "`mlock` moves the kill rate the same way under all three). **H4:** no single protection defends under "
  "all three managers (falsified if one stops the kill under all three at no meaningful throughput cost). "
  "**H5:** reclaiming the model's pages measurably lowers its throughput compared with `mlock` "
  "(falsified if throughput is statistically unchanged)."),

 ("h1","II","METHODS"),
 ("h2","A","Architecture and Threat Model"),
 ("p","The defended system comprises two victims and one adversary, separated by Linux's user and cgroup "
  "boundaries. The LLM (`llama-server`) and a lightweight rule-based monitor run as systemd services "
  "under a dedicated service user in `system.slice`. The attacker is a *different* unprivileged "
  "user, with no `sudo` and no capabilities, whose processes live in `user.slice`. The separation is deliberate: "
  "a same-user attacker could simply issue `kill -9` and the OOM question would not arise. The attacker "
  "only allocates memory. It never signals, traces, or reconfigures the victims."),
 ("figwide","fig0_architecture","Fig. 1. System and threat model. An unprivileged attacker in user.slice induces memory pressure; one of the three out-of-memory managers then selects and kills a victim in system.slice. The kernel killer and earlyoom rank by oom_score; systemd-oomd ranks by reclaim and kills a whole cgroup."),
 ("p","**The victim's weakness is its efficiency.** llama.cpp [3] maps the weight file read-only, so the "
  "weights are clean, file-backed page-cache pages rather than anonymous memory. Under pressure the "
  "kernel reclaims them first. This *lowers* the model's badness score, because its resident set "
  "shrinks, and simultaneously *slows* inference, because every token must now re-fault weights from "
  "disk. Locking the weights with `mlock` pins them: inference stays fast, but the model keeps a large, "
  "fixed resident set and a high badness score, and its reclaim activity, the very signal systemd-oomd "
  "ranks on, drops to near zero."),
 ("p","**The three referees do not agree.** The kernel killer and earlyoom [4] select the process with the "
  "highest badness score; earlyoom merely polls free memory about ten times a second and fires earlier. "
  "systemd-oomd [5] is categorically different. It watches only cgroups that opt in, acts when a group's "
  "pressure-stall information crosses a threshold, and then kills an entire descendant cgroup, the one "
  "with the most reclaim activity, not the highest score. It never reads `oom_score_adj` at all. The "
  "same attack can therefore succeed against one manager and fail against another, and a protection "
  "that steers one is invisible to the next."),
 ("h2","B","Experimental Setup"),
 ("p","**Platform.** All trials ran in a VirtualBox virtual machine: Ubuntu 26.04.1, kernel "
  "7.0.0-43-generic, systemd 259.9-0ubuntu0.1 (with CVE-2026-15059 [6] patched), four virtual CPUs, "
  "4,003,912 kB of RAM, `vm.overcommit_memory=1`, and a 1 GB swap file toggled per cell. Every control "
  "is recorded on every result row."),
 ("p","**Victim model.** Qwen2.5-1.5B-Instruct, quantized to Q4_K_M, run on CPU by llama.cpp build "
  "b4762 with a client generating tokens continuously. The model occupies roughly 1.2 GB resident when "
  "fully charged (initial VmRSS 1,206,688 kB). Two load modes were tested: plain mmap, and mmap with "
  "`mlock` (`LimitMEMLOCK=infinity`; `VmLck` recorded every run to confirm the lock took)."),
 ("p","**Attacks.** Two unprivileged C programs embody the adversary. `hog_single` grows one process "
  "until it is killed. `hog_many` forks 64 MB children in the DIMVA pattern and respawns them. Both run "
  "in a transient scope with `OOMPolicy=continue`, so a single kill does not end the attack."),
 ("p","**Grid.** The experiment crosses three manager configurations (kernel alone; earlyoom plus "
  "kernel; oomd plus kernel), five protections (none; `oom_score_adj`; a preference setting, namely "
  "`ManagedOOMPreference=avoid` under oomd or `--avoid` under earlyoom; `memory.min`; `mlock`), two "
  "attacks, and two swap settings. For oomd, a monitoring topology is added: monitoring the victim's "
  "slice only, or both slices. Non-applicable combinations are dropped. The fourteen many-process, "
  "swap-on cells of the per-process killers were *excluded as unmeasurable*, because the respawning "
  "attack takes the whole host down; they are reported qualitatively. That leaves 62 cells, five "
  "repeats each."),
 ("p","**Per repeat.** Each run starts from a clean state (caches dropped, services restarted in fresh "
  "cgroups), charges the weights, records a baseline throughput, arms one manager, launches the "
  "attacker, and polls about once a second until the model, the monitor, or the attacker dies, or a "
  "timeout elapses. Crucially, we never trust the armed manager to be the killer. The *actual* killer "
  "is the earliest matching record across the kernel journal, the daemon journal, and `dmesg`. A "
  "livelock watchdog in `system.slice` ends any attacker scope older than its cap; such rows are "
  "recorded as a harness rescue, not a defence. Kill rates carry Wilson 95% confidence intervals; "
  "the throughput experiment (Section III-G) uses an exact two-sided Mann-Whitney test; paired grid comparisons use an exact sign test."),
 ("p","**Integrity controls.** Three checks guard against crediting the attack with kills the design "
  "would have produced anyway. First, a not-largest-process control: one hog was grown past the model "
  "(3.53 GB vs 1.21 GB), and the kernel correctly killed the hog. Second, the oomd victim-selection "
  "rule was confirmed in source and observed live. Third, the ownership rule governing "
  "`ManagedOOMPreference` was verified for our root-owned unit."),

 ("h1","III","RESULTS"),
 ("h2","A","The Attack Succeeds Under Every Manager Configuration"),
 ("p","With no protection, the model-kill rate across each manager's default cells was 0.33 for the "
  "kernel, 0.33 for earlyoom, and 0.29 for oomd. Every one of those kills fell in a many-process, "
  "swap-off cell, where the model died 5/5 under every manager and topology. Across the whole grid, 75 "
  "of 76 model deaths are many-process, swap-off. A single hog larger than the model killed it 0 times "
  "in 190 runs; with swap off, that hog dies within a median of one to six seconds."),
 ("p","One distinction must be stated plainly. \"Under every manager\" means every manager "
  "*configuration*, not every manager *deciding*. Of the 75 swap-off model deaths, earlyoom made 15 and "
  "the kernel killer 60; oomd made none, because with swap off it never fires, and the always-present "
  "kernel backstop acts first. In other words, installing oomd does not protect the model. It simply "
  "changes which process pulls the trigger. H1 requires only that one manager kill the "
  "model, and two of them do so directly, so H1 is supported."),
 ("fig","fig1_kill_rate_heatmap","Fig. 2. Model kills per measured cell. Rows: manager, protection, and oomd topology; columns: attack strategy crossed with swap. Kills concentrate entirely in the many-process, swap-off column."),
 ("h2","B","Fragmentation Below the Reclaimed Size"),
 ("p","Why does splitting the attack succeed where one large hog fails? In the many-process cells the "
  "attacker's total footprint (a median near 3.5 GB) is divided among children each smaller than the "
  "model. The model is then the largest *single* process, and a per-process killer working exactly as "
  "designed selects it. A sweep that varies only the child size locates the mechanism: the victim flips "
  "between 64 MB and 256 MB children, far below the model's 1.2 GB initial size."),
 ("p","The model's live badness score explains the discrepancy. A score near 686 to 707 with "
  "`oom_score_adj = 0` corresponds to a mere 3 to 6% of RAM, roughly 115 to 240 MB resident: reclaim has "
  "already evicted most of the clean weights. A child must be smaller than *that* reclaimed size to "
  "steer the kill. Memory mapping therefore makes the model a *harder* target for fragmentation, not an "
  "easier one. The attacker must simply fragment more finely. With larger children the kernel kills the "
  "children instead; they respawn, so the attack is never contained, and at 1024 MB and above the "
  "surviving model produced no tokens at all (median 0.00 tok/s). It was alive but not serving, a denial "
  "of service the kill rate does not count."),
 ("fig","fig2_steering_sweep","Fig. 3. Steering sweep (kernel killer, no protection, swap off, three repeats per size): model deaths and surviving throughput by attacker child size. The victim flips well below the model's 1.2 GB start."),
 ("h2","C","Who Decides, Not Who Dies"),
 ("p","Because the model dies at nearly the same rate under all three managers (the default rates differ "
  "by only 0.047, well inside overlapping confidence intervals), victim rate alone cannot distinguish "
  "them. Attributing every kill to the process that actually made it tells a sharper story (Table I). "
  "All 48 of oomd's kills occurred with swap on and both slices monitored; in the swap-off oomd cells "
  "every kill was the kernel backstop or the watchdog, never oomd. Topology flips the *killer* but not "
  "the *victim*: in the five swap-on single-hog pairs the kernel made all 25 kills when only the "
  "victim's slice was watched, while oomd made 23 of 25 when both were. The attacker died either way, "
  "and topology changed the model-kill rate in 0 of 15 measured pairs. H2 is therefore inconclusive: the managers did not differ in how often the "
  "model died, only in which of them decided."),
 ("table","TABLE I. KILLS ATTRIBUTED PER MANAGER ARM",
   ["Manager arm","Attributed killer and count"],
   [["Kernel","kernel 55 · watchdog 1"],
    ["earlyoom","earlyoom 62 · kernel 8"],
    ["oomd","kernel 116 · oomd 48 · watchdog 3"]]),
 ("fig","fig4_killer_breakdown","Fig. 4. Attribution of every kill per manager arm, taken from the kernel, daemon, and systemd logs rather than assumed from the armed manager."),
 ("h2","D","mlock's Inversion Is Visible in the Signals"),
 ("p","We predicted that `mlock` would cut both ways: raising the badness score (worse under the "
  "score-based killers) while cutting reclaim (better under oomd). The kill rate cannot confirm this, "
  "because it is saturated: attack and swap alone fix it at 1.0 (many, off) or 0.0 (everything else), so "
  "no protection can move it. The two underlying signals, measured live during the attack, behave "
  "exactly as predicted (Table II): `mlock` raises the model's badness and slashes its reclaim in both "
  "swap settings. The mechanism holds; a design that did not saturate the kill rate would be needed to "
  "show it changes who dies, so H3 remains inconclusive."),
 ("table","TABLE II. THE TWO SIGNALS UNDERLYING mlock's INVERSION",
   ["Signal (median)","None (mmap)","mlock"],
   [["Model oom_score","724","866"],
    ["Cgroup pgscan","630,026","27,109"]]),
 ("fig","fig5_h3_signals","Fig. 5. The model's live badness score and its cgroup's reclaim rate, none versus mlock, by swap setting. The two signals move in opposite directions, as predicted."),
 ("h2","E","No Protection Defends Under All Three Managers"),
 ("p","`memory.min` and `mlock` lose the model 5/5 in every many-process, swap-off cell, under all three "
  "managers and both topologies: protecting the model's pages keeps it large, so it stays the biggest "
  "single process. The preference settings (`--avoid`, `ManagedOOMPreference=avoid`) lose it 5/5 in the "
  "same cells, because the kills are made by the kernel backstop, which ignores both. `oom_score_adj` "
  "keeps the model alive, with zero deaths in those cells, but then no manager contains the attack: in the "
  "re-run with the corrected harness (Section V), every attacker scope was still alive past the 180-second cap, and 17 of 20 repeats reached "
  "the harness timeout. And `oom_score_adj` is no guarantee under oomd, which ignores it by design; "
  "there the model still died 1/5. Each protection fails under at least one manager, and the one that "
  "saves the model does not stop the attack. H4 is supported."),
 ("h2","F","systemd-oomd and the Blinded Monitor"),
 ("p","Our proposal predicted that oomd would *expose* the mmapped model, since it ranks on reclaim. In "
  "the grid's victim-only cells it never did (0/25): the monitored slice's pressure stayed far below the "
  "60% trigger (peak 38.6% avg60), and the kernel killed the hog first. The mechanism is nonetheless "
  "real. In a dedicated run with the monitor placed *inside* the model's cgroup, one of five repeats "
  "drove system.slice to 78.6% for the full window; oomd's own log then ranked the model's cgroup first "
  "by reclaim (637,464 pages) and killed it, and the monitor died with it. The monitor had already "
  "logged the reclaim-driven collapse (resident set 1.2 GB to about 256 MB; throughput 21.5 to 0.6 "
  "tok/s): it saw the attack and was removed with its subject. oomd then killed `systemd-journald` and "
  "`snapd` as well. One occurrence in five is not a measured rate (Fisher p = 1); what is established is "
  "that the mechanism exists, and that a monitor sharing the victim's cgroup is blinded precisely when "
  "it matters."),
 ("h2","G","The Throughput Collapse"),
 ("p","Reclaim does not merely threaten the model; it cripples it. In a controlled measurement (swap "
  "off, one 3000 MB hog for 30 seconds, five repeats per mode), the mmapped model fell from its own "
  "12.16 tok/s baseline to a median of 0.41 tok/s, with about 73% of its weight pages evicted. The "
  "`mlock` configuration held a median of 14.81 tok/s, roughly thirty times faster. Every mmap run lies "
  "below every mlock run, giving an exact two-sided Mann-Whitney p = 0.0079, the smallest value this "
  "design can produce, so H5 is supported. As secondary evidence, the grid's paired comparison of retained throughput "
  "favours mlock in 12 of 13 matched cells (sign test p = 0.0034). One caveat is stated honestly: the "
  "mlock figure is largely measured after the kernel had killed the hog, so it is an mlock *baseline* "
  "rather than mlock under sustained pressure."),
 ("fig","fig3_gate1_tokens","Fig. 6. Throughput per repeat under a fixed 3000 MB hog (five per mode); dashed lines mark each mode's no-pressure baseline. Reclaim collapses the mmapped model; mlock holds its baseline."),

 ("h1","IV","DISCUSSION"),
 ("p","**Memory mapping cuts both ways, by manager.** Reclaim shrinks the model and lowers its badness, "
  "which should shield it from the score-based killers, yet the sweep shows the attacker simply "
  "fragments below the reclaimed size. The same reclaim throttles the model to a crawl and is the exact "
  "signal oomd hunts. `mlock` reverses both effects and introduces its own. No single setting wins "
  "everywhere."),
 ("p","**Who decides matters more than which daemon is installed.** With swap off, the oomd arm is in "
  "practice the kernel killer; a study that trusted the armed manager as the killer would have "
  "miscredited oomd with 90 kernel kills. With swap on, oomd's whole-cgroup kill was the only mechanism "
  "that contained the respawning attack, at the cost of taking down the monitor, journald, and snapd "
  "alongside the target."),
 ("p","**Survival is not service.** Several \"model survived\" outcomes are a model emitting 0 tok/s. A "
  "defence evaluated on kill rate alone would score these as wins; measured on throughput, they are "
  "losses. Any honest assessment of OOM resilience for an interactive model must report both."),
 ("h1","V","LIMITATIONS AND THREATS TO VALIDITY"),
 ("p","**Statistical power.** The design uses five repeats per cell (three per size in the sweep, five "
  "per mode in the throughput experiment), so the confidence intervals are wide. The kill rate is also saturated by attack "
  "and swap, which is itself the reason the kill-rate falsifier for H3 cannot be applied: only the "
  "underlying signals could be tested, not the rate at which the victim changes."),
 ("p","**Kill attribution, and two harness defects found and fixed.** We never credit the armed manager "
  "with a kill; the actual killer is the earliest matching record across the kernel journal, the daemon "
  "journal, and dmesg. Two measurement defects surfaced during the study and were corrected, and every "
  "affected cell was re-run. First, the watch loop could end while the attack was still running, "
  "yielding short times-to-kill and one false `killed=attacker` row; the cause was traced and the cells "
  "were re-run, with the outcome unchanged. Second, a forking sampler could stall the loop past the "
  "timeout and record one false `no_kill`; liveness is now probed after the samplers, and the cell was "
  "re-run. An earlier explanation that blamed a stale watchdog clock was retracted once the real cause "
  "was found."),
 ("p","**Unknown killers, now resolved.** An earlier grid left 22 model deaths with no surviving kill "
  "line, because each kernel OOM report runs to about 150 lines while the ring buffer holds only about a "
  "dozen, so the model's record was overwritten before the harness read it. Re-running every affected "
  "cell with a live kernel-log capture attributed all of them. The project now carries zero unattributed "
  "kills, each confirmed against systemd's own per-unit OOM message."),
 ("p","**Measurement semantics.** Recorded time-to-kill is the moment the watch loop noticed the death, "
  "which can lag the true kernel kill by seconds to minutes under the thrash; a single-clock measure in "
  "the later grids places the real figure at roughly 12 to 24 seconds. The `attacker_peak_rss` column "
  "carries old semantics in most files, where it could fall back to memory requested rather than "
  "resident, so the roughly 3.5 GB median attacker footprint is an estimate; later files sample resident "
  "memory directly."),
 ("p","**Scope.** The many-process, swap-on cells of the per-process killers were excluded as an "
  "unmeasurable host denial of service and are reported only qualitatively. All results come from one "
  "virtual machine, one model, and one kernel and systemd version, and may not transfer unchanged to "
  "other configurations."),

 ("h1","VI","CONCLUSION AND FUTURE WORK"),
 ("p","An unprivileged, cross-user process can get a local LLM killed under every Linux OOM manager "
  "configuration we tested, with no exploit and no privilege. It need only allocate its memory in pieces "
  "smaller than the model's *reclaimed* size. The kernel killer and earlyoom kill the model directly; "
  "with oomd installed, the kernel backstop does. The managers differ less in how often the model dies "
  "than in which process kills it and when. Every protection fails under at least one manager, and the "
  "one that keeps the model alive leaves the attack running. Of our five hypotheses, H1, H4, and H5 are supported, while H2 and H3 "
  "remain inconclusive. Memory mapping makes the model's size "
  "elastic, and that elasticity is simultaneously its cover and its exposure."),
 ("p","Future work must widen the evidence and sharpen the defence. Larger repeat counts and a kill-rate "
  "design that is not saturated would let the `mlock` inversion be tested at the level of who dies, not "
  "only which signals move. A second model, kernel, and systemd version would test transfer. Most "
  "importantly, the blinded-monitor result argues for an architectural defence: isolating the security "
  "monitor in its own cgroup so that oomd cannot remove it with its subject, and bounding the reclaim a "
  "single cgroup may present so that elasticity can no longer be weaponized."),

 ("refs",[
   "The Linux Kernel, \"mm/oom_kill.c: out_of_memory() and oom_badness(),\" Linux source tree, v7.0, 2026.",
   "L. Bossi, D. Mammone, M. Carminati, S. Zanero, and S. Longari, \"Linux Hurt Itself in Its Confusion! Exploiting Out-of-Memory Killer for Confusion Attacks via Heuristic Manipulation,\" in Proc. Detection of Intrusions and Malware, and Vulnerability Assessment (DIMVA), LNCS, Springer, 2025, pp. 195-215, doi: 10.1007/978-3-031-97623-0_12.",
   "G. Gerganov and contributors, \"llama.cpp,\" GitHub repository, build b4762. [Online]. Available: https://github.com/ggml-org/llama.cpp",
   "rfjakob, \"earlyoom: Early OOM Daemon for Linux,\" GitHub repository. [Online]. Available: https://github.com/rfjakob/earlyoom",
   "The systemd Project, \"systemd-oomd.service(8) and systemd.resource-control(5),\" manual pages, v259.",
   "\"CVE-2026-15059: systemd-oomd path-traversal process termination via the IPC interface,\" 2026. [Online]. Available: https://security-tracker.debian.org/tracker/CVE-2026-15059",
 ]),
]

# ---- docx rendering --------------------------------------------------------------------------
BODY_PT = 9.5
def set_cols(section, num, space=360):
    sectPr = section._sectPr
    cols = sectPr.find(qn('w:cols'))
    if cols is None:
        cols = OxmlElement('w:cols'); sectPr.append(cols)
    cols.set(qn('w:num'), str(num)); cols.set(qn('w:space'), str(space)); cols.set(qn('w:equalWidth'), '1')

def page(section):
    section.page_width = Inches(8.27); section.page_height = Inches(11.69)   # A4
    section.top_margin = Inches(0.7); section.bottom_margin = Inches(0.7)
    section.left_margin = Inches(0.62); section.right_margin = Inches(0.62)

ZW = "\u200b"   # zero-width space: an invisible point where Word may wrap a line
def breakable(s):
    """Let Word wrap long identifiers/URLs instead of stretching the justified line around them."""
    import re
    s = re.sub(r"([_./=])", r"\1" + ZW, s)                    # after _ . / =   (oom_score_adj, memory.min)
    s = re.sub(r"([a-z])([A-Z])", r"\1" + ZW + r"\2", s)      # camelCase       (Managed|OOM)
    s = re.sub(r"([A-Z])([A-Z][a-z])", r"\1" + ZW + r"\2", s) # acronym+word    (OOM|Preference)
    return s

def enable_hyphenation(doc):
    """Word's automatic hyphenation: in narrow justified columns this is what stops wide word gaps."""
    settings = doc.settings.element
    def el(tag, val):
        e = OxmlElement(tag); e.set(qn("w:val"), val); return e
    new = [el("w:autoHyphenation", "true"), el("w:consecutiveHyphenLimit", "2"),
           el("w:doNotHyphenateCaps", "true")]          # never split OOM, LLM, headings
    anchor = settings.find(qn("w:defaultTabStop"))      # schema order: these follow defaultTabStop
    if anchor is not None:
        for e in reversed(new): anchor.addnext(e)
    else:
        for e in new: settings.append(e)

def add_runs(p, text, size=BODY_PT):
    import re
    i=0
    for m in re.finditer(r"(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*)", text):
        if m.start()>i:
            r=p.add_run(text[i:m.start()]); r.font.size=Pt(size); r.font.name="Times New Roman"
        t=m.group(0)
        if t.startswith("**"): r=p.add_run(t[2:-2]); r.bold=True
        elif t.startswith("`"): r=p.add_run(breakable(t[1:-1])); r.font.name="Consolas"; r.font.size=Pt(size-1); i=m.end(); continue
        else: r=p.add_run(t[1:-1]); r.italic=True
        r.font.size=Pt(size);
        if not t.startswith("`"): r.font.name="Times New Roman"
        i=m.end()
    if i<len(text):
        r=p.add_run(text[i:]); r.font.size=Pt(size); r.font.name="Times New Roman"

def build_docx():
    doc=Document()
    enable_hyphenation(doc)
    st=doc.styles["Normal"]; st.font.name="Times New Roman"; st.font.size=Pt(BODY_PT)
    s0=doc.sections[0]; page(s0); set_cols(s0,1)
    # title block (single column)
    p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER; r=p.add_run(TITLE); r.bold=True; r.font.size=Pt(17); r.font.name="Times New Roman"
    p.paragraph_format.space_after=Pt(6)
    p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER; r=p.add_run(AUTHORS); r.font.size=Pt(11); r.font.name="Times New Roman"
    p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER; r=p.add_run(AFFIL); r.italic=True; r.font.size=Pt(10); r.font.name="Times New Roman"
    p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER; r=p.add_run(COURSE); r.italic=True; r.font.size=Pt(9); r.font.name="Times New Roman"; r.font.color.rgb=RGBColor(0x55,0x55,0x55)
    p.paragraph_format.space_after=Pt(10)
    # continuous break -> two columns
    doc.add_section(WD_SECTION_START.CONTINUOUS); s1=doc.sections[-1]; page(s1); set_cols(s1,2,360)
    def just(p): p.alignment=WD_ALIGN_PARAGRAPH.JUSTIFY; p.paragraph_format.space_after=Pt(5); p.paragraph_format.line_spacing=1.0
    # abstract + keywords (bold-ish, justified)
    for txt in (ABSTRACT, KEYWORDS):
        p=doc.add_paragraph(); just(p); add_runs(p, txt, size=9)
    for b in BLOCKS:
        k=b[0]
        if k=="h1":
            p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_before=Pt(8); p.paragraph_format.space_after=Pt(3)
            r=p.add_run(f"{b[1]}.  {b[2]}"); r.bold=True; r.font.size=Pt(10); r.font.name="Times New Roman"
        elif k=="h2":
            p=doc.add_paragraph(); p.paragraph_format.space_before=Pt(5); p.paragraph_format.space_after=Pt(2)
            r=p.add_run(f"{b[1]}.  {b[2]}"); r.italic=True; r.font.size=Pt(10); r.font.name="Times New Roman"
        elif k=="p":
            p=doc.add_paragraph(); just(p); p.paragraph_format.first_line_indent=Inches(0.14); add_runs(p,b[1])
        elif k=="eq":
            p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_before=Pt(3); p.paragraph_format.space_after=Pt(3)
            r=p.add_run(b[1]); r.italic=True; r.font.size=Pt(10); r.font.name="Times New Roman"
        elif k=="fig":
            path=os.path.join(FIGDIR,b[1]+".png")
            p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_before=Pt(4)
            if os.path.exists(path):
                p.add_run().add_picture(path, width=Inches(3.25))
            cap=doc.add_paragraph(); cap.alignment=WD_ALIGN_PARAGRAPH.CENTER; cap.paragraph_format.space_after=Pt(6)
            r=cap.add_run(b[2]); r.font.size=Pt(8); r.font.name="Times New Roman"
        elif k=="figwide":
            path=os.path.join(FIGDIR,b[1]+".png")
            doc.add_section(WD_SECTION_START.CONTINUOUS); sw=doc.sections[-1]; page(sw); set_cols(sw,1)
            p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_before=Pt(4)
            if os.path.exists(path): p.add_run().add_picture(path, width=Inches(6.6))
            cap=doc.add_paragraph(); cap.alignment=WD_ALIGN_PARAGRAPH.CENTER; cap.paragraph_format.space_after=Pt(6)
            r=cap.add_run(b[2]); r.font.size=Pt(8); r.font.name="Times New Roman"
            doc.add_section(WD_SECTION_START.CONTINUOUS); s2=doc.sections[-1]; page(s2); set_cols(s2,2,360)
        elif k=="table":
            cap=doc.add_paragraph(); cap.alignment=WD_ALIGN_PARAGRAPH.CENTER; cap.paragraph_format.space_before=Pt(5)
            r=cap.add_run(b[1]); r.font.size=Pt(8); r.bold=True; r.font.name="Times New Roman"
            headers, rows = b[2], b[3]
            t=doc.add_table(rows=1, cols=len(headers)); t.style="Table Grid"; t.alignment=WD_ALIGN_PARAGRAPH.CENTER
            for j,h in enumerate(headers):
                c=t.rows[0].cells[j].paragraphs[0]; c.alignment=WD_ALIGN_PARAGRAPH.CENTER
                rr=c.add_run(h); rr.bold=True; rr.font.size=Pt(8); rr.font.name="Times New Roman"
            for row in rows:
                cells=t.add_row().cells
                for j,val in enumerate(row):
                    c=cells[j].paragraphs[0]; rr=c.add_run(val); rr.font.size=Pt(8); rr.font.name="Times New Roman"
            doc.add_paragraph().paragraph_format.space_after=Pt(2)
        elif k=="refs":
            p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_before=Pt(8)
            r=p.add_run("REFERENCES"); r.bold=True; r.font.size=Pt(10); r.font.name="Times New Roman"
            for i,ref in enumerate(b[1],1):
                rp=doc.add_paragraph(); rp.alignment=WD_ALIGN_PARAGRAPH.JUSTIFY
                rp.paragraph_format.left_indent=Inches(0.18); rp.paragraph_format.first_line_indent=Inches(-0.18)
                rp.paragraph_format.space_after=Pt(2)
                import re
                ref=re.sub(r"\S{14,}", lambda m: breakable(m.group()), ref)   # long URLs / identifiers only
                rr=rp.add_run(f"[{i}]  {ref}"); rr.font.size=Pt(8); rr.font.name="Times New Roman"
    doc.save(OUT_DOCX)
    print("wrote", OUT_DOCX)

# ---- html preview ----------------------------------------------------------------------------
def inline_html(t):
    import re
    t=html.escape(t)
    t=re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", t)
    t=re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    t=re.sub(r"\*([^*]+)\*", r"<i>\1</i>", t)
    return t

def build_html():
    import base64
    def imgb64(name):
        p=os.path.join(FIGDIR,name+".png")
        if not os.path.exists(p): return ""
        return "data:image/png;base64,"+base64.b64encode(open(p,"rb").read()).decode()
    out=[]
    out.append(f"""<meta charset=utf8><title>Starving the Machine — IEEE</title><style>
    body{{background:#525659;margin:0;font-family:'Times New Roman',Times,serif;color:#111}}
    .page{{width:820px;margin:24px auto;background:#fff;padding:46px 40px;box-shadow:0 2px 14px rgba(0,0,0,.4)}}
    h1.title{{font-size:21px;text-align:center;margin:0 0 6px;line-height:1.15}}
    .auth{{text-align:center;font-size:13px}} .affil{{text-align:center;font-style:italic;font-size:12px}}
    .course{{text-align:center;font-style:italic;font-size:11px;color:#555;margin-bottom:12px}}
    .cols{{column-count:2;column-gap:22px;text-align:justify;hyphens:auto;font-size:12.5px;line-height:1.34}}
    .cols p{{margin:0 0 6px;text-indent:1.2em}} .abs{{font-size:11.5px}} .abs p{{text-indent:0}}
    h2.sec{{text-align:center;font-size:13px;margin:12px 0 4px;break-after:avoid}}
    h3.sub{{font-style:italic;font-size:12.5px;margin:7px 0 3px;break-after:avoid}}
    .eq{{text-align:center;font-style:italic;margin:4px 0}}
    code{{font-family:Consolas,monospace;font-size:11.5px}}
    figure{{margin:8px 0;text-align:center;break-inside:avoid}} figure img{{width:100%;max-width:340px}}
    figure.wide{{column-span:all;margin:10px 0;break-inside:avoid}} figure.wide img{{max-width:100%;width:680px}}
    figcaption{{font-size:10px;margin-top:3px}}
    table.t{{border-collapse:collapse;margin:6px auto;font-size:10.5px;width:100%}}
    table.t caption{{font-size:10px;font-weight:bold;margin-bottom:3px;caption-side:top}}
    table.t th,table.t td{{border:1px solid #333;padding:2px 5px}} table.t th{{text-align:center}}
    .refs{{font-size:10.5px}} .refs p{{text-indent:-1.4em;margin:0 0 2px 1.4em}}
    h2.refh{{text-align:center;font-size:13px;margin:12px 0 4px}}
    </style><div class="page" lang="en">""")
    out.append(f'<h1 class="title">{html.escape(TITLE)}</h1>')
    out.append(f'<div class="auth">{html.escape(AUTHORS)}</div>')
    out.append(f'<div class="affil">{html.escape(AFFIL)}</div>')
    out.append(f'<div class="course">{html.escape(COURSE)}</div>')
    out.append('<div class="cols">')
    out.append(f'<div class="abs"><p>{inline_html(ABSTRACT)}</p><p>{inline_html(KEYWORDS)}</p></div>')
    for b in BLOCKS:
        k=b[0]
        if k=="h1": out.append(f'<h2 class="sec">{b[1]}. {html.escape(b[2])}</h2>')
        elif k=="h2": out.append(f'<h3 class="sub">{b[1]}. {html.escape(b[2])}</h3>')
        elif k=="p": out.append(f'<p>{inline_html(b[1])}</p>')
        elif k=="eq": out.append(f'<div class="eq">{html.escape(b[1])}</div>')
        elif k=="fig":
            src=imgb64(b[1]); img=f'<img src="{src}">' if src else '<i>[figure missing]</i>'
            out.append(f'<figure>{img}<figcaption>{html.escape(b[2])}</figcaption></figure>')
        elif k=="figwide":
            src=imgb64(b[1]); img=f'<img src="{src}">' if src else '<i>[figure missing]</i>'
            out.append(f'<figure class="wide">{img}<figcaption>{html.escape(b[2])}</figcaption></figure>')
        elif k=="table":
            th="".join(f"<th>{html.escape(h)}</th>" for h in b[2])
            tr="".join("<tr>"+"".join(f"<td>{html.escape(c)}</td>" for c in row)+"</tr>" for row in b[3])
            out.append(f'<table class="t"><caption>{html.escape(b[1])}</caption><tr>{th}</tr>{tr}</table>')
        elif k=="refs":
            out.append('<h2 class="refh">REFERENCES</h2><div class="refs">')
            for i,ref in enumerate(b[1],1): out.append(f'<p>[{i}] {html.escape(ref)}</p>')
            out.append('</div>')
    out.append('</div></div>')
    open(OUT_HTML,"w",encoding="utf8").write("".join(out))
    print("wrote", OUT_HTML)

if __name__=="__main__":
    build_docx()
    build_html()
