"""Deterministic citation/wording reminders. No model SDK or scoring dependency."""
import re

RULE_VERSION = "draft_rules_only_1"

def rule_issues(draft, labels):
    issues = []
    references = re.findall(r"\[S[^\]\n]*(?:\]|(?=\n|$))", draft)
    valid = []
    for label in references:
        good = bool(re.fullmatch(r"\[S\d+\]",label))
        if not good or label[1:-1] not in labels:
            issues.append(dict(type="citation_invalid",quote=label,
                reason="來源標籤格式錯誤或不屬於這次檢索；不可作為有效引用。",source_ids=[],needs_human_review=True))
        else:
            valid.append(label)
    if not valid:
        issues.append(dict(type="citation_review",quote="",
            reason="原草稿沒有有效來源標籤。若含政策、流程或承諾，請核對依據；單純說明目前資料不足不因此視為違規。",
            source_ids=[],needs_human_review=True))
    for match in re.finditer(r"知識庫|內部\s*Prompt|system\s+prompt", draft, flags=re.IGNORECASE):
        issues.append(dict(type="internal_wording",quote=match.group(),reason="這是內部系統用語，請確認是否適合對客戶呈現。",
                           source_ids=[],needs_human_review=True))
    return issues
