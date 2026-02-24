
import pandas as pd
import re

CANON_UKG = ['Employee ID','Employee Name','Date','Pay code','Amount','Wages']
CANON_PAYROLL = ['Employee ID','Employee Name','Pay Period','Date','Pay code','Hours','Units','Amount','Raw Source']

SYN_UKG = {
    'Employee ID': ['employee id','employee number','person number','emp id','payroll number'],
    'Employee Name': ['employee name','name'],
    'Date': ['date','work date','apply date','shift date','day'],
    'Pay code': ['pay code','paycode','pay code name','paycode name','entitlements','earning'],
    'Amount': ['amount','total','qty','quantity','hours','units'],
    'Wages': ['wages','total pay','gross','value','amount paid']
}

SYN_PAYROLL = {
    'Employee ID': ['employee id','employee number','person number','emp id','payroll number','employee number'],
    'Employee Name': ['employee name','name'],
    'Pay Period': ['pay period','period'],
    'Date': ['date','work date','apply date','earning date'],
    'Pay code': ['pay code','paycode','entitlements','earnings','element'],
    'Hours': ['hours','hrs'],
    'Units': ['units','unit'],
    'Amount': ['amount','total','gross','value','total pay'],
}


def _norm(s: str) -> str:
    return re.sub(r'\s+',' ', str(s).strip().lower())


def auto_map(df: pd.DataFrame, syn: dict) -> dict:
    cols=list(df.columns)
    norm_cols={_norm(c): c for c in cols}
    out={}
    for canon, syns in syn.items():
        found=None
        for s in [canon]+syns:
            key=_norm(s)
            if key in norm_cols:
                found=norm_cols[key]; break
            for nc, orig in norm_cols.items():
                if key and key in nc:
                    found=orig; break
            if found: break
        out[canon]=found
    return out


def _parse_dates(series: pd.Series, dayfirst_default: bool=True) -> pd.Series:
    d1=pd.to_datetime(series, errors='coerce', dayfirst=dayfirst_default)
    if d1.notna().mean() < 0.5:
        d2=pd.to_datetime(series, errors='coerce', dayfirst=not dayfirst_default)
        if d2.notna().mean() > d1.notna().mean():
            return d2.dt.date
    return d1.dt.date


def normalize(df: pd.DataFrame, canon_cols: list, syn: dict, col_map: dict|None=None,
              dayfirst: bool=True, source_label: str|None=None) -> pd.DataFrame:
    df=df.copy()
    df.columns=[str(c).strip() for c in df.columns]
    if col_map is not None:
        col_map={k:(None if v is None else str(v).strip()) for k,v in col_map.items()}
    if col_map is None:
        col_map=auto_map(df,syn)

    out=pd.DataFrame(columns=canon_cols)
    for c in canon_cols:
        src=col_map.get(c)
        out[c]=df[src] if (src and src in df.columns) else pd.NA

    if 'Employee ID' in out.columns:
        out['Employee ID']=out['Employee ID'].astype('string').str.strip()
    if 'Employee Name' in out.columns:
        out['Employee Name']=out['Employee Name'].astype('string').str.strip()
    if 'Pay code' in out.columns:
        out['Pay code']=out['Pay code'].astype('string').str.strip()
    if 'Date' in out.columns:
        out['Date']=_parse_dates(out['Date'], dayfirst_default=dayfirst)

    for num in ['Amount','Wages','Hours','Units']:
        if num in out.columns:
            out[num]=pd.to_numeric(out[num], errors='coerce')

    if source_label and 'Raw Source' in out.columns:
        out['Raw Source']=source_label

    return out


def normalize_ukg(df: pd.DataFrame, col_map: dict|None=None, dayfirst: bool=True) -> pd.DataFrame:
    return normalize(df, CANON_UKG, SYN_UKG, col_map=col_map, dayfirst=dayfirst)


def normalize_payroll(df: pd.DataFrame, col_map: dict|None=None, dayfirst: bool=True, source_label: str='Payroll') -> pd.DataFrame:
    return normalize(df, CANON_PAYROLL, SYN_PAYROLL, col_map=col_map, dayfirst=dayfirst, source_label=source_label)
