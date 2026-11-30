"""District evidence from literal names and explicitly sourced landmark records."""
from dataclasses import asdict, is_dataclass
import re

import config


def _aliases(names):
    result = []
    for name in names:
        result.append(name)
        if len(name) > 2 and name.endswith(("区", "县", "市")):
            result.append(name[:-1])
    return list(dict.fromkeys(result))


def district_landmarks(plan):
    """Return audited discovery hints without changing the requested targets."""
    value = asdict(plan) if is_dataclass(plan) else dict(plan)
    table = getattr(config, "DISTRICT_LANDMARKS", {}).get(value.get("city"), {})
    return list(dict.fromkeys(landmark for district, landmarks in table.items()
        if any(name in _aliases([district]) for name in value.get("districts", []))
        for landmark in landmarks))


def _contains(name, subject):
    # 平度市南村镇 does not name 市南区.
    return bool(re.search(re.escape(name) + (r"(?!村|镇)" if name in {"市南", "市北"} else ""), subject))


def district_evidence(title, text, captions, plan):
    value = asdict(plan) if is_dataclass(plan) else dict(plan)
    requested = value.get("districts", [])
    if not requested:
        return {"status": "not_requested", "evidence_type": "", "evidence": ""}
    names = _aliases(requested)
    headline = re.sub(r"\s+", "", str(title or ""))
    for name in names:
        if _contains(name, headline):
            return {"status": "confirmed", "evidence_type": "title", "evidence": name}
    known = [x for x in config.CITY_LOCATION_TERMS.get(value.get("city"), ())
             if x != value.get("city") and x.endswith(("区", "县", "市"))]
    # The existing Qingdao configuration also uses 崂山 without its 区 suffix.
    if value.get("city") == "青岛":
        known.append("崂山区")
    for name in _aliases(known):
        if name not in names and name in headline:
            return {"status": "mismatch", "evidence_type": "title", "evidence": name}
    # A clear opening venue outranks an incidental mention in extended reading.
    lead = re.sub(r"\s+", "", str(text or ""))[:500]
    for other in known:
        if any(name in _aliases([other]) for name in requested):
            continue
        match = re.search(r"在(?:青岛市|青岛)?" + re.escape(other) + r"[^。；]{0,45}(?:启动|举行|举办|开幕)", lead)
        if match:
            return {"status": "mismatch", "evidence_type": "opening_venue", "evidence": match.group(0)}
    for field, text_value in (("article_text", text), ("media_caption", captions)):
        compact = re.sub(r"\s+", "", str(text_value or ""))
        for name in names:
            if _contains(name, compact):
                return {"status": "confirmed", "evidence_type": field, "evidence": name}
    # Only literal landmark evidence in this article can use an audited mapping.
    for field, text_value in (("title", headline), ("media_caption", captions), ("article_text", text)):
        compact = re.sub(r"\s+", "", str(text_value or ""))
        for landmark in district_landmarks(value):
            if landmark not in compact:
                continue
            for district, records in ((key.split(":", 1)[1], records) for key, records in
                    getattr(config, "DISTRICT_LANDMARK_EVIDENCE", {}).items()
                    if key.startswith(value.get("city", "") + ":")):
                if not any(name in _aliases([district]) for name in requested):
                    continue
                source = next((row for row in records if landmark in row["landmarks"]), None)
                if source:
                    return {"status": "confirmed", "evidence_type": "verified_landmark_" + field,
                            "evidence": landmark, "mapping_source": source["source_url"],
                            "mapping_evidence": source["evidence"]}
    return {"status": "uncertain", "evidence_type": "", "evidence": ""}
