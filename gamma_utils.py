
import re
import pandas as pd

INVALID_TOKENS = {"?","??","???","UNKNOWN","NULL","N/A","NA","TBD","<NONE>","NONE"}
_INVISIBLE_RE = re.compile(r"[\u200B\u200C\u200D\u2060\uFEFF]")


def normalize_code(s: str) -> str:
    txt = str(s)
    txt = txt.replace("\u00A0", " ").replace("\u202F", " ")
    txt = _INVISIBLE_RE.sub("", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


def normalize_key(s: str) -> str:
    return re.sub(r"\s+", " ", normalize_code(s)).strip().upper()


def normalize_paycode_for_join(s: str) -> str:
    return normalize_key(s)


def compact_key(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", normalize_key(s))


def strip_oracle_prefix(element: str) -> str:
    e = normalize_code(element)
    e = re.sub(r"^[A-Z]{1,3}\s+", "", e)
    e = re.sub(r"\s+", " ", e).strip()
    return e


def is_invalid_paycode(code: str) -> bool:
    c = normalize_code(code)
    if c == "":
        return True
    if c.upper() in INVALID_TOKENS:
        return True
    if not re.search(r"[A-Za-z0-9]", c):
        return True
    return False


def split_invalid_paycodes(df: pd.DataFrame, paycode_col: str, source_label: str):
    t=df.copy()
    t[paycode_col]=t[paycode_col].astype(str).map(normalize_code)
    t['invalid_paycode']=t[paycode_col].map(is_invalid_paycode)
    invalid=t[t['invalid_paycode']].copy()
    invalid['issue_type']='INVALID_PAYCODE'
    invalid['severity']='WARNING'
    invalid['source']=source_label
    valid=t[~t['invalid_paycode']].copy()
    return valid, invalid


def sanitize_mapping_df(mapping_df: pd.DataFrame, ukg_col: str, payslip_col: str):
    df=mapping_df.copy()
    df[ukg_col]=df[ukg_col].astype(str).map(normalize_code)
    df[payslip_col]=df[payslip_col].astype(str).map(normalize_code)
    df['invalid_kronos']=df[ukg_col].map(is_invalid_paycode)
    df['invalid_payslip']=df[payslip_col].map(is_invalid_paycode)
    invalid=df[df['invalid_kronos']|df['invalid_payslip']].copy()
    clean=df[~(df['invalid_kronos']|df['invalid_payslip'])].copy()
    return clean, invalid


def detect_mapping_columns_semantic(df: pd.DataFrame):
    cols=[c for c in df.columns]
    low={c: str(c).strip().lower() for c in cols}
    ukg_terms=['ukg','kronos','timekeeping','time','paycode','pay code','pay_code','code']
    pay_terms=['payslip','payroll','entitlement','earning','wage','element','oracle','jde']
    def score(col, terms):
        name=low[col]
        return sum(1 for t in terms if t in name)
    scored=[(c, score(c, ukg_terms), score(c, pay_terms)) for c in cols]
    ukg_col=max(scored, key=lambda x: (x[1], -x[2]))[0] if scored else None
    payroll_col=max([x for x in scored if x[0]!=ukg_col], key=lambda x: (x[2], -x[1]))[0] if len(scored)>1 else None
    notes=[]
    if ukg_col: notes.append(f"UKG-like column detected: '{ukg_col}'")
    if payroll_col: notes.append(f"Payroll-like column detected: '{payroll_col}'")
    return ukg_col, payroll_col, notes
