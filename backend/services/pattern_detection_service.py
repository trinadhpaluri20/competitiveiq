"""Deterministic Stage 6C historical pattern detection engine (zero Groq / Hindsight calls)."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Literal, Optional, Sequence, Set, Tuple
from urllib.parse import urlsplit

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ai_engine.hindsight_service import _slugify
from backend.models import CollectedContent, Competitor, CompetitorEvent
from backend.schemas.stage5e import (
    BehaviouralChangeOut,
    DeterministicEventLinkOut,
    EmergingTrendOut,
    EventHistoricalComparisonOut,
    ProbableDuplicateGroupOut,
    RepeatedStrategyOut,
    SupportingEventRef,
    TimelinePatternsEvidenceMetaOut,
    TimelinePatternsResponse,
)
from backend.services.intelligence_service import ensure_utc
from backend.services.stage5e_helpers import event_to_supporting_ref

# Conservative thresholds so sparse datasets honestly emit insufficient_data.
MIN_BEHAVIOURAL_WINDOW_EVENTS = 3
BEHAVIOURAL_COUNT_DELTA_MIN = 2
BEHAVIOURAL_COUNT_RATIO_MIN = 0.40
BEHAVIOURAL_SHARE_SHIFT_PP_MIN = 25.0
THIN_CONTENT_CHAR_THRESHOLD = 160
SAME_CATEGORY_MAX_GAP_DAYS = 60
DUPLICATE_MAX_DAY_SPAN = 2

_CONFIDENCE_RANK = {"high": 3, "medium": 2, "low": 1}
_HS_STATUS_RANK = {"retained": 3, "skipped_duplicate": 2, "pending": 1, "failed": 0}

_DASH_RE = re.compile(r"[\u2010\u2011\u2012\u2013\u2014\u2015\u2212\-]+")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
_MULTI_WS_RE = re.compile(r"\s+")
_TOKEN_RE = re.compile(r"[a-z][a-z0-9]{2,}")

# Broad stopwords and generic announcement words that must NOT link unrelated events.
_STOPWORDS: frozenset[str] = frozenset(
    {
        "the", "and", "for", "that", "with", "this", "from", "are", "was", "were",
        "been", "being", "have", "has", "had", "into", "over", "under", "about",
        "after", "before", "between", "through", "during", "without", "within",
        "also", "than", "then", "them", "they", "their", "there", "these", "those",
        "what", "when", "where", "which", "while", "will", "would", "could", "should",
        "can", "may", "might", "must", "its", "our", "your", "his", "her", "more",
        "most", "some", "such", "only", "both", "each", "many", "much", "very", "new",
        "now", "not", "all", "any", "but", "out", "off", "one", "two", "three", "four",
        "five", "first", "last", "next", "high", "low", "well", "way", "use", "used",
        "using", "make", "makes", "making", "made", "help", "helps", "helping", "work",
        "works", "working", "show", "shows", "shown", "turn", "turns", "turning",
        "allow", "allows", "allowing", "provide", "provides", "provided", "include",
        "includes", "including", "support", "supports", "supported", "enable", "enables",
        "design", "designed", "build", "built", "building", "launch", "launched",
        "launching", "release", "released", "releases", "notes", "announce", "announced",
        "announces", "announcement", "introducing", "introduce", "introduced", "update",
        "updated", "updates", "updating", "feature", "features", "company", "companies",
        "organization", "organizations", "platform", "system", "systems", "model",
        "models", "tool", "tools", "service", "services", "product", "products",
        "technology", "technologies", "capability", "capabilities", "performance",
        "approach", "result", "results", "data", "information", "users", "user",
        "people", "world", "global", "today", "recent", "recently", "latest", "beta",
        "public", "general", "available", "availability", "report", "reports", "paper",
        "blog", "post", "page", "link", "text", "source", "stated", "states", "explicitly",
        "aim", "aims", "aiming", "focus", "focused", "focuses", "based", "advance",
        "advances", "advancing", "improve", "improves", "improved", "evolving", "evolve",
        "pushing", "frontier", "next", "level", "state", "art", "year", "years", "month",
        "months", "day", "days", "week", "weeks", "time", "times", "january", "february",
        "march", "april", "june", "july", "august", "september", "october", "november",
        "december", "2024", "2025", "2026", "2027", "openai", "google", "deepmind",
        "anthropic", "claude", "gemini", "gpt", "artificial", "intelligence",
        "demonstrate", "demonstrates", "demonstrated", "specific", "specifically",
        "detail", "details", "detailed", "change", "changes", "new", "natural", "across",
        "toward", "towards", "via", "per", "own", "how", "why", "who", "what", "taught",
        "everyone", "making", "more", "helpful", "faster", "better", "longer", "short",
        "named", "published", "publish", "publishing", "called", "titled", "labeled",
        "shared", "shares", "sharing", "posted", "issued", "written", "noted", "added",
        "expanded", "described", "mentioned", "covered", "covering", "featuring", "featured",
    }
)

# Curated cross-competitor strategic themes (matched ONLY on explicit textual evidence).
_CANONICAL_THEME_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "AI Agents",
        (
            r"\bai agents?\b",
            r"\bagentic\b",
            r"\bmulti[- ]agent\b",
            r"\bcreative agent\b",
            r"\bcoding agent\b",
            r"\bautonomous agent\b",
            r"\bagent workflows?\b",
        ),
    ),
    (
        "Cybersecurity",
        (
            r"\bcyber ?defense\b",
            r"\bcybersecurity\b",
            r"\bsecurity reviews?\b",
            r"\bsecurity testing\b",
            r"\bcryptograph(?:y|ic)\b",
            r"\bvulnerabilit(?:y|ies)\b",
            r"\bthreat detection\b",
            r"\bzero[- ]day\b",
        ),
    ),
    (
        "Scientific Research",
        (
            r"\bprotein[- ]design\b",
            r"\bprotein structure\b",
            r"\balphafold\b",
            r"\bkinome\b",
            r"\bmolecular\b",
            r"\btelescope\b",
            r"\bdwarf planet\b",
            r"\bscientific literature\b",
            r"\bscientific discovery\b",
            r"\bscientific workflows?\b",
            r"\bgenomic\b",
            r"\bcell(?:ular)?\b",
        ),
    ),
    (
        "Developer Tools",
        (
            r"\bopentelemetry\b",
            r"\btelemetry\b",
            r"\bcompliance api\b",
            r"\bactivity feed\b",
            r"\bauthentication\b",
            r"\bsign in with\b",
            r"\bdeveloper tools?\b",
            r"\bapi\b",
            r"\bsdk\b",
            r"\brelease notes\b",
            r"\bconnectors?\b",
        ),
    ),
    (
        "Creative & Media AI",
        (
            r"\bmusic generation\b",
            r"\bcreative tools?\b",
            r"\blyria\b",
            r"\bvideo generation\b",
            r"\bimage generation\b",
            r"\bfilmmakers?\b",
            r"\bmusicians?\b",
            r"\bco[- ]production\b",
        ),
    ),
    (
        "Conversational AI",
        (
            r"\bnatural conversations?\b",
            r"\bduplex\b",
            r"\bgemini live\b",
            r"\bvoice\b",
            r"\bconversation into connection\b",
            r"\breal[- ]time conversation\b",
        ),
    ),
    (
        "Safety & Governance",
        (
            r"\balignment\b",
            r"\brisk assessments?\b",
            r"\brisk report\b",
            r"\bgovernance\b",
            r"\bsafety\b",
            r"\bpost[- ]election\b",
            r"\beconomic index\b",
            r"\bsafeguards?\b",
        ),
    ),
    (
        "AI Infrastructure & Hardware",
        (
            r"\bmodel hardware\b",
            r"\bpower grid\b",
            r"\bgrid congestion\b",
            r"\bhardware standard\b",
            r"\binfrastructure\b",
            r"\bdata centers?\b",
            r"\bgpus?\b",
            r"\btpus?\b",
            r"\bsemiconductor\b",
        ),
    ),
    (
        "Enterprise AI",
        (
            r"\benterprise\b",
            r"\bcommercial\b",
            r"\bcustomer support\b",
            r"\btelekom\b",
            r"\bbrex\b",
            r"\bworkflow automation\b",
        ),
    ),
    (
        "Pricing & Packaging",
        (
            r"\bpricing change\b",
            r"\bprice cut\b",
            r"\bprice drop\b",
            r"\bprice increase\b",
            r"\bpricing tier\b",
            r"\bsubscription pricing\b",
            r"\bper[- ]token pricing\b",
            r"\bper million tokens\b",
        ),
    ),
)

_COMPILED_THEME_PATTERNS: tuple[tuple[str, tuple[re.Pattern[str], ...]], ...] = tuple(
    (label, tuple(re.compile(pat, re.IGNORECASE) for pat in patterns))
    for label, patterns in _CANONICAL_THEME_PATTERNS
)


@dataclass
class _EventFeatures:
    event: CompetitorEvent
    competitor: Competitor
    ref: SupportingEventRef
    effective_date: datetime
    normalized_title: str
    title_tokens: Set[str]
    url_fragment: str
    content_length: Optional[int]
    is_thin: bool
    canonical_themes: List[str]
    specific_terms: Set[str]
    bigrams: Set[str]
    body_tokens: Set[str]
    mentioned_competitors: List[str]
    mentioned_competitor_ids: Set[int]
    is_probable_duplicate: bool = False
    duplicate_of_event_id: Optional[int] = None
    duplicate_group_id: Optional[str] = None


@dataclass
class _PatternAnalysisBundle:
    features_by_id: Dict[int, _EventFeatures]
    ordered_features: List[_EventFeatures]
    duplicate_groups: List[ProbableDuplicateGroupOut]
    duplicate_group_by_event_id: Dict[int, ProbableDuplicateGroupOut]
    duplicate_event_ids: Set[int]
    active_features: List[_EventFeatures] = field(default_factory=list)


def normalize_event_title(title: str) -> str:
    """Normalize event titles safely across Unicode dashes, accents, and whitespace."""
    raw = unicodedata.normalize("NFKC", (title or "").strip().lower())
    raw = _DASH_RE.sub(" ", raw)
    raw = _NON_ALNUM_RE.sub(" ", raw)
    return _MULTI_WS_RE.sub(" ", raw).strip()


def _extract_url_fragment(url: Optional[str]) -> str:
    if not url:
        return ""
    try:
        return urlsplit(url.strip()).fragment.strip().lower()
    except ValueError:
        return ""


def _tokenize_specific(text: str) -> Set[str]:
    norm = unicodedata.normalize("NFKC", (text or "").lower())
    norm = _DASH_RE.sub(" ", norm)
    tokens: Set[str] = set()
    for tok in _TOKEN_RE.findall(norm):
        if tok not in _STOPWORDS:
            tokens.add(tok)
    return tokens


def _extract_meaningful_bigrams(text: str) -> Set[str]:
    norm = unicodedata.normalize("NFKC", (text or "").lower())
    norm = _DASH_RE.sub(" ", norm)
    words = [w for w in _TOKEN_RE.findall(norm)]
    bigrams: Set[str] = set()
    for left, right in zip(words, words[1:]):
        if left not in _STOPWORDS and right not in _STOPWORDS:
            bigrams.add(f"{left} {right}")
    return bigrams


def _jaccard(a: Set[str], b: Set[str]) -> float:
    if not a or not b:
        return 0.0
    union_len = len(a | b)
    if union_len == 0:
        return 0.0
    return len(a & b) / union_len


def _build_competitor_alias_map(
    competitors: Sequence[Competitor],
) -> Dict[int, Tuple[str, Set[str]]]:
    """Build conservative word-boundary company name aliases for joint-event detection."""
    alias_map: Dict[int, Tuple[str, Set[str]]] = {}
    for comp in competitors:
        aliases: Set[str] = set()
        name_clean = normalize_event_title(comp.name)
        if len(name_clean) >= 3:
            aliases.add(name_clean)
        for part in re.split(r"[/(),]+", comp.name or ""):
            part_clean = normalize_event_title(part)
            if len(part_clean) >= 4:
                aliases.add(part_clean)
            for word in part_clean.split():
                if len(word) >= 6 and word not in ("google", "global", "research", "system", "models", "company"):
                    aliases.add(word)
        if "deepmind" in name_clean:
            aliases.add("google deepmind")
            aliases.add("deepmind")
        if "openai" in name_clean:
            aliases.add("openai")
        if "anthropic" in name_clean:
            aliases.add("anthropic")
        alias_map[comp.id] = (comp.name, aliases)
    return alias_map


def _detect_mentioned_competitors(
    text: str,
    primary_competitor_id: int,
    alias_map: Dict[int, Tuple[str, Set[str]]],
) -> Tuple[List[str], Set[int]]:
    """Detect other tracked competitors explicitly mentioned inside an event's text."""
    norm_text = normalize_event_title(text)
    if not norm_text:
        return [], set()

    mentioned_names: List[str] = []
    mentioned_ids: Set[int] = set()
    for cid, (comp_name, aliases) in alias_map.items():
        if cid == primary_competitor_id:
            continue
        for alias in sorted(aliases, key=len, reverse=True):
            if re.search(rf"\b{re.escape(alias)}\b", norm_text):
                mentioned_names.append(comp_name)
                mentioned_ids.add(cid)
                break
    return sorted(mentioned_names), mentioned_ids


_THEME_BIGRAM_PHRASES: frozenset[str] = frozenset(
    {
        "cyber defense",
        "security review",
        "security reviews",
        "protein design",
        "scientific research",
        "scientific literature",
        "scientific workflows",
        "music generation",
        "creative tools",
        "natural conversations",
        "creative agent",
        "coding agent",
        "autonomous agent",
        "risk assessment",
        "risk assessments",
        "risk report",
        "post election",
        "economic index",
        "power grid",
        "grid congestion",
        "model hardware",
        "hardware standard",
        "compliance api",
        "activity feed",
        "developer tools",
        "release notes",
        "agent workflows",
        "agentic workflows",
        "threat detection",
        "vulnerability discovery",
        "video generation",
        "image generation",
        "dwarf planet",
        "molecular structure",
        "molecular structures",
    }
)


def _extract_canonical_themes(text: str) -> List[str]:
    themes: List[str] = []
    for label, patterns in _COMPILED_THEME_PATTERNS:
        if any(p.search(text) for p in patterns):
            themes.append(label)
    return themes


def _effective_date(ev: CompetitorEvent) -> datetime:
    return ensure_utc(ev.published_at) or ensure_utc(ev.collected_at) or datetime.now(timezone.utc)


def _is_thin_event(ev: CompetitorEvent, content_length: Optional[int]) -> bool:
    if content_length is not None and content_length < THIN_CONTENT_CHAR_THRESHOLD:
        return True
    if ev.confidence == "low" and len(ev.summary or "") < 240 and not (ev.prices_or_metrics_json or []):
        return True
    return False


def _richness_sort_key(feat: _EventFeatures) -> Tuple[int, int, int, int]:
    """Select the richest, highest-confidence stored event as canonical in a duplicate group."""
    body_len = feat.content_length if feat.content_length is not None else len(feat.event.summary or "")
    conf_rank = _CONFIDENCE_RANK.get((feat.event.confidence or "").lower(), 0)
    hs_rank = _HS_STATUS_RANK.get((feat.event.hindsight_status or "").lower(), 0)
    return (conf_rank, body_len, hs_rank, -feat.event.id)


def _build_event_features(
    rows: Sequence[Tuple[CompetitorEvent, Competitor]],
    *,
    alias_map: Dict[int, Tuple[str, Set[str]]],
    content_lengths: Optional[Dict[int, int]] = None,
) -> List[_EventFeatures]:
    lengths = content_lengths or {}
    features: List[_EventFeatures] = []
    for ev, comp in rows:
        facts_text = " ".join(str(x) for x in (ev.verified_facts_json or []))
        feats_text = " ".join(str(x) for x in (ev.key_features_json or []))
        combined_text = " ".join(filter(None, [ev.title, ev.summary, feats_text, facts_text]))
        entity_text = " ".join(filter(None, [ev.title, ev.summary, facts_text]))
        title_norm = normalize_event_title(ev.title)
        title_tokens = _tokenize_specific(ev.title)
        body_tokens = _tokenize_specific(" ".join(filter(None, [ev.summary, facts_text])))
        specific_terms = _tokenize_specific(combined_text)
        bigrams = _extract_meaningful_bigrams(combined_text)
        themes = _extract_canonical_themes(combined_text)
        mentioned_names, mentioned_ids = _detect_mentioned_competitors(
            entity_text, comp.id, alias_map
        )
        c_len = lengths.get(ev.content_id)
        is_thin = _is_thin_event(ev, c_len)

        features.append(
            _EventFeatures(
                event=ev,
                competitor=comp,
                ref=event_to_supporting_ref(ev, competitor_name=comp.name),
                effective_date=_effective_date(ev),
                normalized_title=title_norm,
                title_tokens=title_tokens,
                url_fragment=_extract_url_fragment(ev.source_url),
                content_length=c_len,
                is_thin=is_thin,
                canonical_themes=themes,
                specific_terms=specific_terms,
                bigrams=bigrams,
                body_tokens=body_tokens,
                mentioned_competitors=mentioned_names,
                mentioned_competitor_ids=mentioned_ids,
            )
        )

    features.sort(key=lambda f: (f.effective_date, f.event.id))
    return features


def _are_probable_duplicates(
    a: _EventFeatures,
    b: _EventFeatures,
) -> Tuple[bool, float, Literal["high", "medium", "low"], str]:
    """Return (is_dup, score, confidence, rationale) without collapsing distinct fragment entries."""
    if a.competitor.id != b.competitor.id or a.event.id == b.event.id:
        return False, 0.0, "low", ""

    day_span = abs((a.effective_date.date() - b.effective_date.date()).days)
    if day_span > DUPLICATE_MAX_DAY_SPAN:
        return False, 0.0, "low", ""

    body_sim = _jaccard(a.body_tokens, b.body_tokens)
    title_exact = bool(a.normalized_title) and a.normalized_title == b.normalized_title
    title_sim = _jaccard(a.title_tokens, b.title_tokens)

    # CRITICAL GUARD: Changelog / release-note entries sharing canonical_url + title with
    # DISTINCT URL fragments (#opentelemetry-out-of-beta vs #sign-in-with-claude) are distinct
    # product updates unless their bodies are virtually identical.
    same_canonical = (a.event.canonical_url or "").strip().lower() == (
        b.event.canonical_url or ""
    ).strip().lower()
    distinct_fragments = bool(a.url_fragment and b.url_fragment and a.url_fragment != b.url_fragment)
    if same_canonical and distinct_fragments and body_sim < 0.72:
        return False, 0.0, "low", ""

    if title_exact and a.event.category == b.event.category and not distinct_fragments:
        score = round(min(1.0, 0.85 + 0.15 * max(body_sim, 0.4 if day_span == 0 else 0.2)), 2)
        conf: Literal["high", "medium", "low"] = "high" if day_span <= 1 else "medium"
        return (
            True,
            score,
            conf,
            (
                f"Same competitor, normalized title '{a.normalized_title}', category '{a.event.category}', "
                f"and {day_span}d date gap across separate sources without conflicting URL fragments."
            ),
        )

    if (
        not distinct_fragments
        and len(a.title_tokens) >= 4
        and len(b.title_tokens) >= 4
        and title_sim >= 0.85
        and a.event.category == b.event.category
    ):
        score = round(min(0.95, 0.70 * title_sim + 0.30 * body_sim), 2)
        return (
            True,
            score,
            "medium",
            (
                f"Near-identical title tokens (Jaccard={title_sim:.2f}), same competitor, same category "
                f"'{a.event.category}', and {day_span}d date gap."
            ),
        )

    if (
        not distinct_fragments
        and not same_canonical
        and a.event.category == b.event.category
        and len(a.body_tokens) >= 4
        and len(b.body_tokens) >= 4
        and len(a.title_tokens) >= 2
        and len(b.title_tokens) >= 2
        and body_sim >= 0.72
        and title_sim >= 0.45
    ):
        score = round(0.50 * title_sim + 0.50 * body_sim, 2)
        return (
            True,
            score,
            "medium",
            (
                f"High summary/fact overlap (Jaccard={body_sim:.2f}) and title similarity "
                f"({title_sim:.2f}) within {day_span}d for the same competitor."
            ),
        )

    return False, 0.0, "low", ""


def _build_analysis_bundle(
    rows: Sequence[Tuple[CompetitorEvent, Competitor]],
    *,
    all_competitors: Sequence[Competitor],
    content_lengths: Optional[Dict[int, int]] = None,
    include_duplicates: bool = False,
) -> _PatternAnalysisBundle:
    alias_map = _build_competitor_alias_map(all_competitors)
    features = _build_event_features(rows, alias_map=alias_map, content_lengths=content_lengths)
    features_by_id = {f.event.id: f for f in features}

    # Union-Find clustering for probable duplicates (strictly non-destructive).
    parent: Dict[int, int] = {f.event.id: f.event.id for f in features}
    pair_meta: Dict[Tuple[int, int], Tuple[float, Literal["high", "medium", "low"], str]] = {}

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(x: int, y: int) -> None:
        rx, ry = find(x), find(y)
        if rx != ry:
            parent[max(rx, ry)] = min(rx, ry)

    for i in range(len(features)):
        for j in range(i + 1, len(features)):
            is_dup, score, conf, rationale = _are_probable_duplicates(features[i], features[j])
            if is_dup:
                union(features[i].event.id, features[j].event.id)
                key = (min(features[i].event.id, features[j].event.id), max(features[i].event.id, features[j].event.id))
                pair_meta[key] = (score, conf, rationale)

    clusters: Dict[int, List[_EventFeatures]] = defaultdict(list)
    for feat in features:
        clusters[find(feat.event.id)].append(feat)

    duplicate_groups: List[ProbableDuplicateGroupOut] = []
    dup_group_by_eid: Dict[int, ProbableDuplicateGroupOut] = {}
    dup_eids: Set[int] = set()

    for root_id, members in sorted(clusters.items()):
        if len(members) < 2:
            continue
        ordered_members = sorted(members, key=_richness_sort_key, reverse=True)
        canonical = ordered_members[0]
        secondaries = sorted(ordered_members[1:], key=lambda f: f.event.id)
        all_ids = sorted(m.event.id for m in members)
        dates = [m.effective_date for m in members]
        date_span = abs((max(dates).date() - min(dates).date()).days)
        group_id = f"dup-{canonical.competitor.id}-{canonical.event.id}"

        best_score = 0.0
        best_conf: Literal["high", "medium", "low"] = "medium"
        best_rationale = "Probable cross-source duplicate detected deterministically."
        for m1_idx in range(len(all_ids)):
            for m2_idx in range(m1_idx + 1, len(all_ids)):
                meta = pair_meta.get((all_ids[m1_idx], all_ids[m2_idx]))
                if meta and meta[0] >= best_score:
                    best_score, best_conf, best_rationale = meta

        group_out = ProbableDuplicateGroupOut(
            group_id=group_id,
            competitor_id=canonical.competitor.id,
            competitor_name=canonical.competitor.name,
            canonical_event_id=canonical.event.id,
            duplicate_event_ids=[s.event.id for s in secondaries],
            all_event_ids=all_ids,
            normalized_title=canonical.normalized_title,
            date_span_days=date_span,
            confidence=best_conf,
            similarity_score=best_score,
            rationale=best_rationale,
            supporting_events=[m.ref for m in sorted(members, key=lambda x: x.event.id)],
        )
        duplicate_groups.append(group_out)

        canonical.duplicate_group_id = group_id
        dup_group_by_eid[canonical.event.id] = group_out
        for sec in secondaries:
            sec.is_probable_duplicate = True
            sec.duplicate_of_event_id = canonical.event.id
            sec.duplicate_group_id = group_id
            dup_group_by_eid[sec.event.id] = group_out
            dup_eids.add(sec.event.id)

    active_features = (
        list(features)
        if include_duplicates
        else [f for f in features if not f.is_probable_duplicate]
    )

    return _PatternAnalysisBundle(
        features_by_id=features_by_id,
        ordered_features=features,
        duplicate_groups=duplicate_groups,
        duplicate_group_by_event_id=dup_group_by_eid,
        duplicate_event_ids=dup_eids,
        active_features=active_features,
    )


def _direction_between(anchor: _EventFeatures, other: _EventFeatures) -> Tuple[Literal["preceding", "subsequent", "same_day"], int]:
    days_diff = (other.effective_date.date() - anchor.effective_date.date()).days
    if days_diff < 0:
        return "preceding", abs(days_diff)
    if days_diff > 0:
        return "subsequent", days_diff
    # Same calendar day: break ties cleanly with exact timestamps / IDs.
    if (other.effective_date, other.event.id) < (anchor.effective_date, anchor.event.id):
        return "preceding", 0
    if (other.effective_date, other.event.id) > (anchor.effective_date, anchor.event.id):
        return "subsequent", 0
    return "same_day", 0


def _compute_avg_gap_days(dates: Sequence[datetime]) -> Optional[float]:
    unique_days = sorted({d.date() for d in dates})
    if len(unique_days) < 2:
        return None
    gaps = [(b - a).days for a, b in zip(unique_days, unique_days[1:])]
    return round(sum(gaps) / len(gaps), 1)


def _score_pair_relationship(
    anchor: _EventFeatures,
    other: _EventFeatures,
    dup_group_by_eid: Dict[int, ProbableDuplicateGroupOut],
) -> Optional[DeterministicEventLinkOut]:
    """Compute a single typed deterministic connection between two distinct events."""
    if anchor.event.id == other.event.id:
        return None

    direction, days_apart = _direction_between(anchor, other)
    same_comp = anchor.competitor.id == other.competitor.id
    scope: Literal["same_competitor", "cross_competitor"] = (
        "same_competitor" if same_comp else "cross_competitor"
    )

    # 1. Probable duplicate takes highest precedence.
    g_a = dup_group_by_eid.get(anchor.event.id)
    g_b = dup_group_by_eid.get(other.event.id)
    if g_a is not None and g_b is not None and g_a.group_id == g_b.group_id:
        return DeterministicEventLinkOut(
            source_event_id=anchor.event.id,
            event_id=other.event.id,
            relationship_type="possible_duplicate",
            direction=direction,
            scope="same_competitor",
            days_apart=days_apart,
            matched_terms=[anchor.normalized_title],
            confidence=g_a.confidence,
            similarity_score=g_a.similarity_score,
            evidence_rationale=g_a.rationale,
            related_event=other.ref,
        )

    shared_themes = sorted(set(anchor.canonical_themes) & set(other.canonical_themes))
    shared_bigrams = sorted(anchor.bigrams & other.bigrams)
    shared_terms = sorted(anchor.specific_terms & other.specific_terms)
    term_jaccard = _jaccard(anchor.specific_terms, other.specific_terms)

    # 2. Cross-competitor explicit entity mention (e.g., Anthropic/OpenAI joint statement).
    if not same_comp:
        joint_mention = (
            other.competitor.id in anchor.mentioned_competitor_ids
            or anchor.competitor.id in other.mentioned_competitor_ids
        )
        if joint_mention:
            matched = sorted(
                set([anchor.competitor.name, other.competitor.name, *shared_themes, *shared_bigrams[:3]])
            )
            return DeterministicEventLinkOut(
                source_event_id=anchor.event.id,
                event_id=other.event.id,
                relationship_type="shared_entity",
                direction=direction,
                scope="cross_competitor",
                days_apart=days_apart,
                matched_terms=matched[:6],
                confidence="high",
                similarity_score=round(min(1.0, 0.78 + 0.22 * term_jaccard), 2),
                evidence_rationale=(
                    f"Explicit competitor mention links {anchor.competitor.name} and {other.competitor.name}"
                    + (f" on {', '.join(shared_themes[:2])}." if shared_themes else ".")
                ),
                related_event=other.ref,
            )

        non_theme_bigrams = [b for b in shared_bigrams if b not in _THEME_BIGRAM_PHRASES]
        if non_theme_bigrams and len(shared_terms) >= 2:
            matched = sorted(set(shared_themes + non_theme_bigrams[:3] + shared_terms[:3]))[:6]
            return DeterministicEventLinkOut(
                source_event_id=anchor.event.id,
                event_id=other.event.id,
                relationship_type="shared_entity",
                direction=direction,
                scope="cross_competitor",
                days_apart=days_apart,
                matched_terms=matched,
                confidence="medium",
                similarity_score=round(min(0.85, 0.45 + term_jaccard), 2),
                evidence_rationale=(
                    f"Shared specific multi-word entity phrase(s) ({', '.join(non_theme_bigrams[:2])}) across "
                    f"{anchor.competitor.name} and {other.competitor.name}."
                ),
                related_event=other.ref,
            )

        if shared_themes:
            conf_cross: Literal["high", "medium", "low"] = (
                "medium" if (not anchor.is_thin and not other.is_thin and len(shared_themes) >= 1) else "low"
            )
            score = round(min(0.80, 0.42 + 0.12 * len(shared_themes) + 0.30 * term_jaccard), 2)
            return DeterministicEventLinkOut(
                source_event_id=anchor.event.id,
                event_id=other.event.id,
                relationship_type="cross_competitor_parallel",
                direction=direction,
                scope="cross_competitor",
                days_apart=days_apart,
                matched_terms=shared_themes[:4] + shared_terms[:2],
                confidence=conf_cross,
                similarity_score=score,
                evidence_rationale=(
                    f"Both {anchor.competitor.name} and {other.competitor.name} published activity "
                    f"in theme(s): {', '.join(shared_themes[:3])} ({days_apart}d apart)."
                ),
                related_event=other.ref,
            )
        return None

    # 3. Same-competitor theme follow-up or specific-phrase overlap (never generic words alone).
    if shared_themes or len(shared_bigrams) >= 1 or (len(shared_terms) >= 3 and term_jaccard >= 0.12):
        matched_display = shared_themes[:3] + [b for b in shared_bigrams[:2] if b not in shared_themes]
        if not matched_display:
            matched_display = shared_terms[:4]
        conf_same: Literal["high", "medium", "low"] = (
            "high"
            if (shared_themes and len(shared_terms) >= 2 and not anchor.is_thin and not other.is_thin)
            else "medium"
            if (shared_themes or len(shared_bigrams) >= 1)
            else "low"
        )
        score = round(min(0.92, 0.46 + 0.14 * len(shared_themes) + 0.35 * term_jaccard), 2)
        return DeterministicEventLinkOut(
            source_event_id=anchor.event.id,
            event_id=other.event.id,
            relationship_type="same_theme_follow_up",
            direction=direction,
            scope="same_competitor",
            days_apart=days_apart,
            matched_terms=matched_display[:6],
            confidence=conf_same,
            similarity_score=score,
            evidence_rationale=(
                f"Same competitor ({anchor.competitor.name}) activity sharing "
                f"{', '.join(matched_display[:3])} ({days_apart}d apart)."
            ),
            related_event=other.ref,
        )

    # 4. Same-competitor, same non-'other' category sequence within conservative window.
    if (
        anchor.event.category == other.event.category
        and anchor.event.category != "other"
        and days_apart <= SAME_CATEGORY_MAX_GAP_DAYS
    ):
        cat_label = anchor.event.category.replace("_", " ")
        return DeterministicEventLinkOut(
            source_event_id=anchor.event.id,
            event_id=other.event.id,
            relationship_type="same_category_sequence",
            direction=direction,
            scope="same_competitor",
            days_apart=days_apart,
            matched_terms=[anchor.event.category],
            confidence="low" if (anchor.is_thin or other.is_thin) else "medium",
            similarity_score=round(max(0.25, 0.40 - (days_apart / 300.0)), 2),
            evidence_rationale=(
                f"Consecutive {cat_label} event for {anchor.competitor.name} ({days_apart}d apart)."
            ),
            related_event=other.ref,
        )

    return None


def _link_sort_key(link: DeterministicEventLinkOut) -> Tuple[int, int, float, int]:
    type_priority = {
        "possible_duplicate": 5,
        "shared_entity": 4,
        "same_theme_follow_up": 3,
        "cross_competitor_parallel": 2,
        "same_category_sequence": 1,
    }
    return (
        type_priority.get(link.relationship_type, 0),
        _CONFIDENCE_RANK.get(link.confidence, 0),
        link.similarity_score,
        -link.days_apart,
    )


def load_content_lengths(
    db: Session,
    content_ids: Sequence[int],
) -> Dict[int, int]:
    """Fetch character lengths of collected_content bodies cleanly without loading LONGTEXT."""
    if not content_ids:
        return {}
    rows = db.execute(
        select(CollectedContent.id, func.length(CollectedContent.content)).where(
            CollectedContent.id.in_(list(content_ids))
        )
    ).all()
    return {int(cid): int(clen or 0) for cid, clen in rows}


def load_all_competitors(db: Session) -> List[Competitor]:
    """Load all tracked competitors for joint-event alias detection."""
    return list(db.scalars(select(Competitor).order_by(Competitor.id.asc())).all())


class PatternDetectionService:
    """Pure deterministic historical pattern, duplicate, trend, and change detector."""

    @staticmethod
    def annotate_events(
        rows: Sequence[Tuple[CompetitorEvent, Competitor]],
        *,
        all_competitors: Sequence[Competitor],
        content_lengths: Optional[Dict[int, int]] = None,
    ) -> Tuple[Dict[int, _EventFeatures], List[ProbableDuplicateGroupOut]]:
        """Annotate events with non-destructive duplicate flags and joint-competitor mentions."""
        bundle = _build_analysis_bundle(
            rows,
            all_competitors=all_competitors,
            content_lengths=content_lengths,
            include_duplicates=True,
        )
        return bundle.features_by_id, bundle.duplicate_groups

    @staticmethod
    def detect_repeated_strategies(
        bundle: _PatternAnalysisBundle,
        *,
        min_occurrences: int = 2,
        include_duplicates: bool = False,
    ) -> List[RepeatedStrategyOut]:
        """Detect recurring competitor categories and canonical themes (never single events)."""
        threshold = max(2, int(min_occurrences))
        dup_adj = "" if include_duplicates else "deduplicated "
        dup_suffix = " (incl. probable duplicates)" if include_duplicates else ""
        by_comp_cat: Dict[Tuple[int, str], List[_EventFeatures]] = defaultdict(list)
        by_comp_theme: Dict[Tuple[int, str], List[_EventFeatures]] = defaultdict(list)

        for feat in bundle.active_features:
            if feat.event.category != "other":
                by_comp_cat[(feat.competitor.id, feat.event.category)].append(feat)
            for theme in feat.canonical_themes:
                by_comp_theme[(feat.competitor.id, theme)].append(feat)

        results: List[RepeatedStrategyOut] = []

        def _quality(items: Sequence[_EventFeatures]) -> Tuple[Literal["strong", "moderate", "weak"], int, int]:
            distinct_days = len({i.effective_date.date() for i in items})
            thin_cnt = sum(1 for i in items if i.is_thin)
            non_thin = len(items) - thin_cnt
            if len(items) >= 3 and distinct_days >= 2 and thin_cnt <= len(items) // 2 and non_thin >= 2:
                return "strong", distinct_days, thin_cnt
            if len(items) >= 2 and distinct_days >= 2 and non_thin >= 1:
                return "moderate", distinct_days, thin_cnt
            if len(items) >= 3 and non_thin >= 2:
                return "moderate", distinct_days, thin_cnt
            return "weak", distinct_days, thin_cnt

        for (cid, category), items in sorted(by_comp_cat.items()):
            if len(items) < threshold:
                continue
            items_sorted = sorted(items, key=lambda f: (f.effective_date, f.event.id))
            comp_name = items_sorted[0].competitor.name
            qual, distinct_days, thin_cnt = _quality(items_sorted)
            avg_gap = _compute_avg_gap_days([i.effective_date for i in items_sorted])
            cat_label = category.replace("_", " ").title()
            if distinct_days == 1:
                timing_clause = (
                    " (incl. probable duplicates; all on the same calendar date — may reflect a single release bundle)."
                    if include_duplicates
                    else " (all recorded on the same calendar date — may reflect a single release bundle)."
                )
            else:
                gap_clause = f" (avg gap {avg_gap}d)." if avg_gap is not None else "."
                timing_clause = f"{dup_suffix} across {distinct_days} distinct dates{gap_clause}"
            results.append(
                RepeatedStrategyOut(
                    pattern_id=f"strat-cat-{cid}-{_slugify(category)}",
                    competitor_id=cid,
                    competitor_name=comp_name,
                    pattern_kind="category_recurrence",
                    label=f"Repeated {cat_label}",
                    category=category,
                    topic=None,
                    event_count=len(items_sorted),
                    distinct_dates_count=distinct_days,
                    first_seen_at=items_sorted[0].effective_date,
                    last_seen_at=items_sorted[-1].effective_date,
                    avg_gap_days=avg_gap,
                    evidence_quality=qual,
                    thin_events_count=thin_cnt,
                    supporting_event_ids=[i.event.id for i in items_sorted],
                    supporting_events=[i.ref for i in items_sorted],
                    rationale=(
                        f"{comp_name} recorded {len(items_sorted)} {dup_adj}'{cat_label}' events"
                        f"{timing_clause}"
                        + (f" Includes {thin_cnt} thin teaser record(s)." if thin_cnt else "")
                    ),
                )
            )

        for (cid, theme), items in sorted(by_comp_theme.items()):
            if len(items) < threshold:
                continue
            items_sorted = sorted(items, key=lambda f: (f.effective_date, f.event.id))
            comp_name = items_sorted[0].competitor.name
            qual, distinct_days, thin_cnt = _quality(items_sorted)
            avg_gap = _compute_avg_gap_days([i.effective_date for i in items_sorted])
            results.append(
                RepeatedStrategyOut(
                    pattern_id=f"strat-topic-{cid}-{_slugify(theme)}",
                    competitor_id=cid,
                    competitor_name=comp_name,
                    pattern_kind="topic_recurrence",
                    label=f"Recurring focus: {theme}",
                    category=None,
                    topic=theme,
                    event_count=len(items_sorted),
                    distinct_dates_count=distinct_days,
                    first_seen_at=items_sorted[0].effective_date,
                    last_seen_at=items_sorted[-1].effective_date,
                    avg_gap_days=avg_gap,
                    evidence_quality=qual,
                    thin_events_count=thin_cnt,
                    supporting_event_ids=[i.event.id for i in items_sorted],
                    supporting_events=[i.ref for i in items_sorted],
                    rationale=(
                        f"{comp_name} referenced '{theme}' across {len(items_sorted)} {dup_adj}"
                        f"events{dup_suffix} over {distinct_days} distinct date(s)"
                        + (f" (avg gap {avg_gap}d)." if avg_gap is not None else ".")
                        + (f" Includes {thin_cnt} thin teaser record(s)." if thin_cnt else "")
                    ),
                )
            )

        qual_rank = {"strong": 3, "moderate": 2, "weak": 1}
        results.sort(
            key=lambda r: (qual_rank[r.evidence_quality], r.event_count, r.distinct_dates_count),
            reverse=True,
        )
        return results

    @staticmethod
    def detect_behavioural_changes(
        bundle: _PatternAnalysisBundle,
        *,
        window_days: int = 14,
        reference_end: Optional[datetime] = None,
        include_duplicates: bool = False,
    ) -> List[BehaviouralChangeOut]:
        """Compare recent window vs equal-length prior baseline with strict sample thresholds."""
        if not bundle.active_features:
            return []

        end_anchor = ensure_utc(reference_end) or max(f.effective_date for f in bundle.active_features)
        cur_start = end_anchor - timedelta(days=window_days)
        base_end = cur_start
        base_start = base_end - timedelta(days=window_days)

        by_comp: Dict[int, List[_EventFeatures]] = defaultdict(list)
        for feat in bundle.active_features:
            by_comp[feat.competitor.id].append(feat)

        changes: List[BehaviouralChangeOut] = []
        for cid, items in sorted(by_comp.items()):
            items_sorted = sorted(items, key=lambda f: (f.effective_date, f.event.id))
            comp_name = items_sorted[0].competitor.name
            current_items = [
                i for i in items_sorted if cur_start < i.effective_date <= end_anchor
            ]
            baseline_items = [
                i for i in items_sorted if base_start <= i.effective_date <= base_end
            ]

            cur_count = len(current_items)
            base_count = len(baseline_items)
            delta_count = cur_count - base_count

            cur_cats = Counter(i.event.category for i in current_items)
            base_cats = Counter(i.event.category for i in baseline_items)
            all_cats = sorted(set(cur_cats.keys()) | set(base_cats.keys()))

            share_changes: Dict[str, float] = {}
            for cat in all_cats:
                cur_share = (cur_cats[cat] / cur_count * 100.0) if cur_count else 0.0
                base_share = (base_cats[cat] / base_count * 100.0) if base_count else 0.0
                share_changes[cat] = round(cur_share - base_share, 1)

            new_cats = sorted(c for c in cur_cats if base_cats[c] == 0 and cur_cats[c] > 0)
            disappearing_cats = sorted(c for c in base_cats if cur_cats[c] == 0 and base_cats[c] > 0)

            prod_delta = cur_cats.get("product_launch", 0) - base_cats.get("product_launch", 0)
            res_delta = cur_cats.get("research_development", 0) - base_cats.get("research_development", 0)
            high_delta = sum(1 for i in current_items if i.event.importance == "high") - sum(
                1 for i in baseline_items if i.event.importance == "high"
            )

            unique_days = sorted({i.effective_date.date() for i in items_sorted})
            max_gap = (
                max((b - a).days for a, b in zip(unique_days, unique_days[1:]))
                if len(unique_days) >= 2
                else None
            )

            ev_union = sorted(
                {i.event.id: i for i in (baseline_items + current_items)}.values(),
                key=lambda x: (x.effective_date, x.event.id),
            )

            if base_count < MIN_BEHAVIOURAL_WINDOW_EVENTS or cur_count < MIN_BEHAVIOURAL_WINDOW_EVENTS:
                status_val: Literal["detected", "insufficient_data", "no_significant_change"] = "insufficient_data"
                summary = (
                    f"Insufficient data for {comp_name}: baseline window has {base_count} event(s) "
                    f"and current {window_days}d window has {cur_count} event(s) "
                    f"(minimum {MIN_BEHAVIOURAL_WINDOW_EVENTS} per window required)."
                )
            else:
                freq_shift = (
                    abs(delta_count) >= BEHAVIOURAL_COUNT_DELTA_MIN
                    and (abs(delta_count) / max(base_count, 1)) >= BEHAVIOURAL_COUNT_RATIO_MIN
                )
                share_shift = any(abs(pp) >= BEHAVIOURAL_SHARE_SHIFT_PP_MIN for pp in share_changes.values())
                meaningful_new_cat = any(cur_cats[c] >= 2 for c in new_cats)
                meaningful_drop_cat = any(base_cats[c] >= 2 for c in disappearing_cats)

                if freq_shift or share_shift or meaningful_new_cat or meaningful_drop_cat:
                    status_val = "detected"
                    reasons: List[str] = []
                    if freq_shift:
                        direction_word = "increase" if delta_count > 0 else "decrease"
                        reasons.append(f"event frequency {direction_word} ({base_count} -> {cur_count})")
                    top_shifts = sorted(
                        [(c, pp) for c, pp in share_changes.items() if abs(pp) >= BEHAVIOURAL_SHARE_SHIFT_PP_MIN],
                        key=lambda kv: abs(kv[1]),
                        reverse=True,
                    )
                    if top_shifts:
                        c0, pp0 = top_shifts[0]
                        reasons.append(f"{c0.replace('_', ' ')} share shift ({pp0:+.1f} pp)")
                    if meaningful_new_cat:
                        reasons.append(f"new category activity ({', '.join(c for c in new_cats if cur_cats[c] >= 2)})")
                    summary = f"Behavioural shift detected for {comp_name} over {window_days}d windows: " + "; ".join(reasons) + "."
                else:
                    status_val = "no_significant_change"
                    bc_adj = "" if include_duplicates else "deduplicated "
                    bc_suffix = " (incl. probable duplicates)" if include_duplicates else ""
                    summary = (
                        f"No significant behavioural shift for {comp_name}: baseline={base_count} vs "
                        f"current={cur_count} {bc_adj}events{bc_suffix} across {window_days}d windows."
                    )

            changes.append(
                BehaviouralChangeOut(
                    competitor_id=cid,
                    competitor_name=comp_name,
                    status=status_val,
                    current_window_start=cur_start,
                    current_window_end=end_anchor,
                    baseline_window_start=base_start,
                    baseline_window_end=base_end,
                    current_count=cur_count,
                    baseline_count=base_count,
                    delta_count=delta_count,
                    product_launch_delta=prod_delta,
                    research_delta=res_delta,
                    high_importance_delta=high_delta,
                    category_share_changes=share_changes,
                    new_categories=new_cats,
                    disappearing_categories=disappearing_cats,
                    max_activity_gap_days=max_gap,
                    summary=summary,
                    supporting_event_ids=[e.event.id for e in ev_union],
                    supporting_events=[e.ref for e in ev_union],
                )
            )

        return changes

    @staticmethod
    def detect_emerging_trends(
        bundle: _PatternAnalysisBundle,
        *,
        include_duplicates: bool = False,
    ) -> List[EmergingTrendOut]:
        """Detect canonical themes appearing across 2+ distinct competitors conservatively."""
        trend_adj = "" if include_duplicates else "deduplicated "
        trend_suffix = " (incl. probable duplicates)" if include_duplicates else ""
        by_theme: Dict[str, List[_EventFeatures]] = defaultdict(list)
        for feat in bundle.active_features:
            for theme in feat.canonical_themes:
                by_theme[theme].append(feat)

        trends: List[EmergingTrendOut] = []
        for theme, items in sorted(by_theme.items()):
            items_sorted = sorted(items, key=lambda f: (f.effective_date, f.event.id))
            comp_ids = sorted({i.competitor.id for i in items_sorted})
            if len(comp_ids) < 2:
                continue

            comp_names = sorted({i.competitor.name for i in items_sorted})
            distinct_days = len({i.effective_date.date() for i in items_sorted})
            thin_cnt = sum(1 for i in items_sorted if i.is_thin)
            non_thin = len(items_sorted) - thin_cnt

            if non_thin == 0:
                strength: Literal["strong", "moderate", "early_signal", "insufficient_data"] = "insufficient_data"
            elif len(comp_ids) >= 3 and len(items_sorted) >= 4 and distinct_days >= 3 and non_thin >= 3:
                strength = "strong"
            elif len(comp_ids) >= 2 and len(items_sorted) >= 3 and distinct_days >= 2 and non_thin >= 2:
                strength = "moderate"
            elif len(comp_ids) >= 2 and len(items_sorted) >= 2 and non_thin >= 1:
                strength = "early_signal"
            else:
                strength = "insufficient_data"

            joint_mentions = sorted(
                {
                    m
                    for i in items_sorted
                    for m in i.mentioned_competitors
                    if m not in comp_names
                }
            )
            joint_note = (
                f" Additional joint-event mention(s): {', '.join(joint_mentions)}."
                if joint_mentions
                else ""
            )
            thin_note = (
                f" Caution: {thin_cnt}/{len(items_sorted)} supporting record(s) are thin RSS teasers."
                if thin_cnt
                else ""
            )
            trends.append(
                EmergingTrendOut(
                    trend_id=f"trend-{_slugify(theme)}",
                    topic=theme,
                    competitors_involved=comp_names,
                    competitor_ids=comp_ids,
                    distinct_competitors_count=len(comp_ids),
                    event_count=len(items_sorted),
                    distinct_dates_count=distinct_days,
                    first_seen_at=items_sorted[0].effective_date,
                    last_seen_at=items_sorted[-1].effective_date,
                    strength=strength,
                    thin_events_count=thin_cnt,
                    rationale=(
                        f"'{theme}' observed across {len(comp_ids)} distinct competitors "
                        f"({', '.join(comp_names)}) in {len(items_sorted)} {trend_adj}event(s){trend_suffix} "
                        f"across {distinct_days} date(s).{joint_note}{thin_note}"
                    ),
                    supporting_event_ids=[i.event.id for i in items_sorted],
                    supporting_events=[i.ref for i in items_sorted],
                )
            )

        strength_rank = {"strong": 4, "moderate": 3, "early_signal": 2, "insufficient_data": 1}
        trends.sort(
            key=lambda t: (strength_rank[t.strength], t.distinct_competitors_count, t.event_count),
            reverse=True,
        )
        return trends

    @staticmethod
    def build_historical_links(
        bundle: _PatternAnalysisBundle,
        *,
        limit: int = 20,
    ) -> List[DeterministicEventLinkOut]:
        """Compute top deduplicated cross-date links across scoped events."""
        seen_pairs: Set[Tuple[int, int]] = set()
        links: List[DeterministicEventLinkOut] = []
        feats = bundle.ordered_features
        for i in range(len(feats)):
            for j in range(i + 1, len(feats)):
                a, b = feats[i], feats[j]
                pair_key = (min(a.event.id, b.event.id), max(a.event.id, b.event.id))
                if pair_key in seen_pairs:
                    continue
                # Anchor on the later event so direction labels read naturally ('preceding').
                if (b.effective_date, b.event.id) >= (a.effective_date, a.event.id):
                    link = _score_pair_relationship(b, a, bundle.duplicate_group_by_event_id)
                else:
                    link = _score_pair_relationship(a, b, bundle.duplicate_group_by_event_id)
                if link is None:
                    continue
                seen_pairs.add(pair_key)
                links.append(link)

        links.sort(key=_link_sort_key, reverse=True)
        return links[:limit]

    @staticmethod
    def build_links_for_event(
        anchor_event_id: int,
        rows: Sequence[Tuple[CompetitorEvent, Competitor]],
        *,
        all_competitors: Sequence[Competitor],
        content_lengths: Optional[Dict[int, int]] = None,
        limit: int = 12,
    ) -> Tuple[List[DeterministicEventLinkOut], Optional[EventHistoricalComparisonOut], Optional[ProbableDuplicateGroupOut]]:
        """Build deterministic cross-date links & strict past-only history comparison for one event."""
        bundle = _build_analysis_bundle(
            rows,
            all_competitors=all_competitors,
            content_lengths=content_lengths,
            include_duplicates=True,
        )
        anchor = bundle.features_by_id.get(anchor_event_id)
        if anchor is None:
            return [], None, None

        links: List[DeterministicEventLinkOut] = []
        for other in bundle.ordered_features:
            if other.event.id == anchor.event.id:
                continue
            link = _score_pair_relationship(anchor, other, bundle.duplicate_group_by_event_id)
            if link is not None:
                links.append(link)
        links.sort(key=_link_sort_key, reverse=True)

        dup_group = bundle.duplicate_group_by_event_id.get(anchor.event.id)
        same_dup_ids: Set[int] = set(dup_group.all_event_ids) if dup_group else {anchor.event.id}

        # Strictly past-only events for the same competitor (NEVER include future events or duplicate twin).
        prior_same_comp = [
            f
            for f in bundle.ordered_features
            if f.competitor.id == anchor.competitor.id
            and f.event.id not in same_dup_ids
            and (f.effective_date, f.event.id) < (anchor.effective_date, anchor.event.id)
            and f.effective_date <= anchor.effective_date
        ]
        prior_same_cat = [f for f in prior_same_comp if f.event.category == anchor.event.category]

        anchor_themes = set(anchor.canonical_themes)
        prior_same_theme: List[_EventFeatures] = []
        matched_topics: Set[str] = set()
        for pf in prior_same_comp:
            overlap = anchor_themes & set(pf.canonical_themes)
            if overlap:
                prior_same_theme.append(pf)
                matched_topics.update(overlap)

        last_related: Optional[_EventFeatures] = None
        if prior_same_cat:
            last_related = prior_same_cat[-1]
        elif prior_same_theme:
            last_related = prior_same_theme[-1]

        days_since = (
            abs((anchor.effective_date.date() - last_related.effective_date.date()).days)
            if last_related is not None
            else None
        )
        is_first_in_cat = len(prior_same_cat) == 0
        continues_pattern = (len(prior_same_cat) >= 1) or (len(prior_same_theme) >= 1)

        evidence_pool = sorted(
            {f.event.id: f for f in (prior_same_cat + prior_same_theme)}.values(),
            key=lambda x: (x.effective_date, x.event.id),
            reverse=True,
        )[:6]

        cat_label = anchor.event.category.replace("_", " ")
        if is_first_in_cat and not prior_same_theme:
            summary = (
                f"First recorded '{cat_label}' event for {anchor.competitor.name} "
                f"within the stored history ({len(prior_same_comp)} earlier event(s) in other categories)."
            )
        elif prior_same_cat:
            summary = (
                f"Continues {anchor.competitor.name}'s '{cat_label}' history "
                f"({len(prior_same_cat)} earlier event(s); last was {days_since}d prior)."
            )
        else:
            summary = (
                f"First '{cat_label}' event for {anchor.competitor.name}, though related theme(s) "
                f"({', '.join(sorted(matched_topics)[:3])}) appeared in {len(prior_same_theme)} earlier event(s)."
            )

        comparison = EventHistoricalComparisonOut(
            event_id=anchor.event.id,
            competitor_id=anchor.competitor.id,
            competitor_name=anchor.competitor.name,
            category=anchor.event.category,
            previous_same_category_count=len(prior_same_cat),
            previous_total_events_count=len(prior_same_comp),
            last_related_event=last_related.ref if last_related else None,
            days_since_previous=days_since,
            historical_matching_topics=sorted(matched_topics),
            continues_existing_pattern=continues_pattern,
            is_first_in_category=is_first_in_cat,
            mentioned_competitors=anchor.mentioned_competitors,
            is_thin_source_content=anchor.is_thin,
            summary=summary,
            supporting_event_ids=[e.event.id for e in evidence_pool],
            supporting_events=[e.ref for e in evidence_pool],
        )
        return links[:limit], comparison, dup_group

    @staticmethod
    def analyze_events(
        rows: Sequence[Tuple[CompetitorEvent, Competitor]],
        *,
        all_competitors: Sequence[Competitor],
        content_lengths: Optional[Dict[int, int]] = None,
        scope_competitor_id: Optional[int] = None,
        scope_start_date: Optional[datetime] = None,
        scope_end_date: Optional[datetime] = None,
        window_days: int = 14,
        min_occurrences: int = 2,
        include_duplicates: bool = False,
    ) -> TimelinePatternsResponse:
        """Run complete deterministic Stage 6C pattern analysis with zero external API calls."""
        now_utc = datetime.now(timezone.utc)
        norm_start = ensure_utc(scope_start_date)
        norm_end = ensure_utc(scope_end_date)
        resolved_window = max(7, min(180, int(window_days)))
        resolved_min_occ = max(2, int(min_occurrences))

        bundle = _build_analysis_bundle(
            rows,
            all_competitors=all_competitors,
            content_lengths=content_lengths,
            include_duplicates=include_duplicates,
        )

        if not bundle.ordered_features:
            return TimelinePatternsResponse(
                status="insufficient_data",
                generated_at=now_utc,
                scope_competitor_id=scope_competitor_id,
                scope_start_date=norm_start,
                scope_end_date=norm_end,
                evidence_metadata=TimelinePatternsEvidenceMetaOut(
                    total_events_evaluated=0,
                    deduplicated_events_count=0,
                    probable_duplicate_events_count=0,
                    thin_content_events_count=0,
                    min_occurrences_threshold=resolved_min_occ,
                    window_days=resolved_window,
                    include_duplicates=include_duplicates,
                    date_span_days=0,
                    deterministic_only=True,
                    warnings=["No extracted competitor events matched the selected scope."],
                ),
            )

        dates = [f.effective_date for f in bundle.active_features] or [f.effective_date for f in bundle.ordered_features]
        earliest = min(dates)
        latest = max(dates)
        span_days = abs((latest.date() - earliest.date()).days)
        thin_count = sum(1 for f in bundle.active_features if f.is_thin)
        cats_present = dict(Counter(f.event.category for f in bundle.active_features))

        repeated = PatternDetectionService.detect_repeated_strategies(
            bundle,
            min_occurrences=resolved_min_occ,
            include_duplicates=include_duplicates,
        )
        historical_links = PatternDetectionService.build_historical_links(bundle, limit=25)
        behavioural = PatternDetectionService.detect_behavioural_changes(
            bundle,
            window_days=resolved_window,
            reference_end=norm_end or latest,
            include_duplicates=include_duplicates,
        )
        emerging = PatternDetectionService.detect_emerging_trends(
            bundle,
            include_duplicates=include_duplicates,
        )

        warnings: List[str] = []
        if span_days < resolved_window:
            warnings.append(
                f"Historical span covers {span_days} day(s), shorter than one {resolved_window}-day comparison window."
            )
        if bundle.duplicate_event_ids:
            warnings.append(
                f"Detected {len(bundle.duplicate_event_ids)} probable cross-source duplicate event(s)"
                + (
                    " (included in counts because include_duplicates=true)."
                    if include_duplicates
                    else " (excluded from pattern frequency counts; original records preserved)."
                )
            )
        if thin_count > 0:
            warnings.append(
                f"{thin_count} event(s) rely on short teaser/RSS content (<{THIN_CONTENT_CHAR_THRESHOLD} chars) and are down-weighted in evidence strength."
            )
        if all(b.status == "insufficient_data" for b in behavioural):
            warnings.append(
                f"Behavioural change detection reports insufficient_data until competitors reach at least "
                f"{MIN_BEHAVIOURAL_WINDOW_EVENTS} events in both baseline and current {resolved_window}d windows."
            )

        # Collect deduplicated referenced supporting events.
        sup_map: Dict[int, SupportingEventRef] = {f.event.id: f.ref for f in bundle.ordered_features}
        status_val: Literal["completed", "insufficient_data", "partial_degraded"] = (
            "completed"
            if (repeated or emerging or any(b.status != "insufficient_data" for b in behavioural))
            else "insufficient_data"
        )

        return TimelinePatternsResponse(
            status=status_val,
            generated_at=now_utc,
            scope_competitor_id=scope_competitor_id,
            scope_start_date=norm_start,
            scope_end_date=norm_end,
            repeated_strategies=repeated,
            historical_patterns=historical_links,
            behavioural_changes=behavioural,
            emerging_trends=emerging,
            probable_duplicate_groups=bundle.duplicate_groups,
            evidence_metadata=TimelinePatternsEvidenceMetaOut(
                total_events_evaluated=len(bundle.ordered_features),
                deduplicated_events_count=len(bundle.active_features),
                probable_duplicate_events_count=len(bundle.duplicate_event_ids),
                thin_content_events_count=thin_count,
                min_occurrences_threshold=resolved_min_occ,
                window_days=resolved_window,
                include_duplicates=include_duplicates,
                date_span_days=span_days,
                earliest_event_date=earliest,
                latest_event_date=latest,
                categories_present=cats_present,
                deterministic_only=True,
                warnings=warnings,
            ),
            supporting_events=[sup_map[eid] for eid in sorted(sup_map.keys())],
        )

    @staticmethod
    def build_pattern_digest_text(
        rows: Sequence[Tuple[CompetitorEvent, Competitor]],
        *,
        all_competitors: Sequence[Competitor],
        content_lengths: Optional[Dict[int, int]] = None,
        scope_start_date: Optional[datetime] = None,
        scope_end_date: Optional[datetime] = None,
        window_days: int = 14,
        max_chars: int = 1600,
    ) -> str:
        """Render a compact deterministic pattern summary for Groq synthesis prompts."""
        if not rows:
            return "No stored events available for deterministic historical pattern analysis."

        analysis = PatternDetectionService.analyze_events(
            rows,
            all_competitors=all_competitors,
            content_lengths=content_lengths,
            scope_start_date=scope_start_date,
            scope_end_date=scope_end_date,
            window_days=window_days,
            min_occurrences=2,
            include_duplicates=False,
        )
        meta = analysis.evidence_metadata
        lines: List[str] = [
            (
                f"Scope summary: {meta.total_events_evaluated} events "
                f"({meta.deduplicated_events_count} deduplicated, "
                f"{meta.probable_duplicate_events_count} probable duplicates excluded, "
                f"span={meta.date_span_days}d, thin_teasers={meta.thin_content_events_count})."
            )
        ]

        if analysis.repeated_strategies:
            lines.append("Repeated strategies (deterministic, >=2 deduplicated events):")
            for st in analysis.repeated_strategies[:6]:
                ids_str = ",".join(str(x) for x in st.supporting_event_ids[:5])
                lines.append(
                    f"- [{st.competitor_name}] {st.label}: {st.event_count} events / "
                    f"{st.distinct_dates_count}d (quality={st.evidence_quality}, ids=[{ids_str}])"
                )
        else:
            lines.append("Repeated strategies: none met minimum recurrence threshold (>=2).")

        if analysis.emerging_trends:
            lines.append("Cross-competitor themes (deterministic, >=2 competitors):")
            for tr in analysis.emerging_trends[:5]:
                ids_str = ",".join(str(x) for x in tr.supporting_event_ids[:6])
                lines.append(
                    f"- {tr.topic}: {tr.distinct_competitors_count} competitors "
                    f"({', '.join(tr.competitors_involved)}), {tr.event_count} events, "
                    f"strength={tr.strength}, ids=[{ids_str}]"
                )

        if analysis.behavioural_changes:
            lines.append(f"Behavioural change ({meta.window_days}d baseline vs current):")
            for bc in analysis.behavioural_changes[:4]:
                lines.append(
                    f"- {bc.competitor_name}: status={bc.status} "
                    f"(baseline={bc.baseline_count}, current={bc.current_count}, delta={bc.delta_count:+d})"
                )

        if analysis.probable_duplicate_groups:
            lines.append("Probable duplicate groups (excluded from counts, records preserved):")
            for grp in analysis.probable_duplicate_groups[:3]:
                lines.append(
                    f"- {grp.competitor_name} '{grp.normalized_title}': canonical={grp.canonical_event_id}, "
                    f"duplicates={grp.duplicate_event_ids}"
                )

        out = "\n".join(lines)
        if len(out) > max_chars:
            return out[: max_chars - 16].rstrip() + "\n[TRUNCATED]"
        return out
