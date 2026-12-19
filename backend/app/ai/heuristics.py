"""Deterministic fallbacks used when no LLM is configured or an LLM call fails.
They keep the whole pipeline working offline and give the LLM agents a sanity baseline."""
import re

KEYWORDS: dict[str, list[str]] = {
    "roads": ["road", "pothole", "pot hole", "crack", "asphalt", "tar", "footpath", "pavement", "speed breaker",
              "bridge", "culvert", "street damaged", "highway", "రోడ్డు", "గుంత", "గుంతలు", "రహదారి"],
    "water": ["water", "pipe", "pipeline", "leak", "leakage", "tap", "drinking", "supply", "tank", "valve",
              "contaminated", "muddy water", "no water", "borewell", "నీరు", "నీళ్లు", "కుళాయి", "పైపు"],
    "electricity": ["electric", "electricity", "power", "current", "street light", "streetlight", "lamp", "pole",
                    "wire", "transformer", "voltage", "outage", "shock", "spark", "కరెంట్", "విద్యుత్", "లైట్", "స్తంభం"],
    "sanitation": ["garbage", "trash", "waste", "dump", "smell", "mosquito", "toilet", "clean", "dustbin", "sweeping",
                   "dead animal", "చెత్త"],
    "drainage": ["drain", "drainage", "sewage", "sewer", "gutter", "overflow", "manhole", "stagnant", "waterlogging",
                 "water logging", "nala", "canal", "డ్రైనేజ్", "మురుగు", "కాలువ"],
    "construction": ["construction", "building", "illegal", "encroachment", "debris", "unsafe structure", "collapse",
                     "permit", "wall", "compound", "నిర్మాణం", "ఆక్రమణ"],
    "public_services": ["park", "bus stop", "school", "hospital", "public toilet", "stray", "dog", "cattle",
                        "noise", "tree fallen", "fallen tree", "signal", "certificate", "office"],
}

URGENT = ["accident", "injur", "danger", "dangerous", "death", "died", "electrocut", "live wire", "spark", "fire",
          "collapse", "flood", "slip", "falling", "live electric", "wire hanging", "hanging low", "hanging wire", "fell", "hazard", "open manhole", "sewage entering", "child", "children", "school", "hospital", "emergency", "sewage overflow",
          "contaminated", "disease", "dengue", "cholera", "ప్రమాదం", "అత్యవసర"]
LONG_PENDING = re.compile(r"\b(\d+)\s*(days?|weeks?|months?)\b", re.I)


def keyword_scores(text: str) -> dict[str, int]:
    t = text.lower()
    return {cat: sum(1 for k in kws if k in t) for cat, kws in KEYWORDS.items()}


def classify_text(text: str) -> tuple[str | None, float]:
    scores = keyword_scores(text)
    best = max(scores, key=scores.get)
    total = sum(scores.values())
    if scores[best] == 0:
        return None, 0.0
    return best, round(min(0.9, 0.45 + 0.15 * scores[best]) * (scores[best] / total), 2)


def urgency_signals(text: str) -> list[str]:
    t = text.lower()
    found = [w for w in URGENT if w in t]
    m = LONG_PENDING.search(t)
    if m:
        found.append(f"pending {m.group(0)}")
    return found


def priority_from(category: str | None, urgency: list[str], visual_severity: str | None, report_count: int) -> str:
    score = {"electricity": 2, "water": 2, "sanitation": 2, "drainage": 2, "roads": 1, "construction": 1, "public_services": 0}.get(category or "", 0)
    score += min(len(urgency), 3) * 2
    score += {"critical": 4, "high": 3, "medium": 1}.get(visual_severity or "", 0)
    score += min(report_count, 5)
    if score >= 8:
        return "critical"
    if score >= 5:
        return "high"
    if score >= 2:
        return "medium"
    return "low"


EVALUATION_BASE = {
    "roads": dict(severity=55, people=500, effort_hours=16, cost=(15_000, 80_000), risks=["Vehicle accidents", "Two-wheeler skids"],
                  resources=["Road maintenance crew", "Cold-mix/hot-mix asphalt", "Barricades"]),
    "water": dict(severity=60, people=300, effort_hours=12, cost=(5_000, 60_000), risks=["Water wastage", "Contamination of supply"],
                  resources=["Plumbing crew", "Replacement pipes/valves", "Water quality test kit"]),
    "electricity": dict(severity=65, people=400, effort_hours=6, cost=(3_000, 50_000), risks=["Electrocution", "Night-time safety"],
                        resources=["Lineman team", "Ladder/bucket truck", "Replacement lamps or cable"]),
    "sanitation": dict(severity=55, people=600, effort_hours=8, cost=(2_000, 30_000), risks=["Disease vectors (mosquitoes)", "Foul smell"],
                       resources=["Sanitation workers", "Garbage vehicle", "Drain cleaning equipment"]),
    "drainage": dict(severity=60, people=500, effort_hours=10, cost=(3_000, 50_000), risks=["Sewage entering homes", "Waterborne disease"],
                     resources=["Drain cleaning crew", "Desilting machine / jetting vehicle", "Disinfectant"]),
    "construction": dict(severity=45, people=100, effort_hours=24, cost=(0, 20_000), risks=["Structural safety", "Encroachment of public land"],
                         resources=["Town planning inspector", "Notice issuance"]),
    "public_services": dict(severity=35, people=200, effort_hours=8, cost=(1_000, 20_000), risks=["Public inconvenience"],
                            resources=["Field staff"]),
}

# Task templates per category: (title, department category, hours, depends_on indexes)
PLAN_TEMPLATES: dict[str, list[tuple[str, str, int, list[int]]]] = {
    "roads": [
        ("Site inspection and measurement of damaged stretch", "roads", 24, []),
        ("Place barricades / warning signs for public safety", "roads", 12, [0]),
        ("Patch potholes / resurface damaged section", "roads", 72, [0]),
        ("Quality check and upload completion photos", "roads", 24, [2]),
    ],
    "water": [
        ("Inspect pipeline and locate the leak / supply fault", "water", 12, []),
        ("Isolate valve and repair or replace damaged pipeline", "water", 48, [0]),
        ("Test water quality after repair", "water", 24, [1]),
        ("Restore road surface dug up during repair", "roads", 72, [1]),
    ],
    "electricity": [
        ("Inspect pole, wiring and fixture; make area safe", "electricity", 12, []),
        ("Repair / replace street light, cable or fixture", "electricity", 36, [0]),
        ("Night-time verification that lights are working", "electricity", 24, [1]),
    ],
    "sanitation": [
        ("Inspect site and assess garbage / drainage condition", "sanitation", 12, []),
        ("Clear garbage / de-silt drain and disinfect", "sanitation", 24, [0]),
        ("Anti-larval spraying and regular pickup schedule", "sanitation", 48, [1]),
    ],
    "drainage": [
        ("Inspect drain / manhole and locate the blockage", "drainage", 12, []),
        ("De-silt or jet-clean the drain and clear the overflow", "drainage", 24, [0]),
        ("Disinfect the area and spray anti-larval treatment", "sanitation", 24, [1]),
    ],
    "construction": [
        ("Field verification by town planning inspector", "construction", 48, []),
        ("Issue notice / initiate action as per rules", "construction", 72, [0]),
        ("Follow-up inspection and report", "construction", 72, [1]),
    ],
    "public_services": [
        ("Verify the reported issue on site", "public_services", 24, []),
        ("Resolve issue or coordinate with responsible agency", "public_services", 72, [0]),
    ],
}
