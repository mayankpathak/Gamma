
import pandas as pd
from io import BytesIO
from openpyxl import load_workbook
import re

REQUIRED = ['kronos name','payslip name']


def _strict_dedupe(df: pd.DataFrame) -> pd.DataFrame:
    """Stricter dedupe: keep one row per Kronos Name.

    If a Kronos Name maps to multiple Payslip Names across sheets,
    we choose the most frequent Payslip Name (mode).

    Outputs extra columns for transparency:
    - n_payslip_options
    - alt_payslip_names
    - occurrences
    """
    if df.empty:
        return df

    for c in ['Kronos Name','Payslip Name','SourceSheet']:
        if c in df.columns:
            df[c]=df[c].astype(str).str.strip()

    # count occurrences per Kronos->Payslip
    counts=df.groupby(['Kronos Name','Payslip Name']).size().reset_index(name='pair_count')

    # choose best Payslip per Kronos: highest pair_count then alphabetical Payslip Name
    counts=counts.sort_values(['Kronos Name','pair_count','Payslip Name'], ascending=[True,False,True])
    chosen=counts.drop_duplicates(subset=['Kronos Name'], keep='first').copy()

    # alt payslip list + number of options
    alt=counts.groupby('Kronos Name')['Payslip Name'].apply(lambda s: '; '.join(sorted(set(s)))).reset_index(name='alt_payslip_names')
    nopts=counts.groupby('Kronos Name')['Payslip Name'].nunique().reset_index(name='n_payslip_options')

    chosen=chosen.merge(alt, on='Kronos Name', how='left').merge(nopts, on='Kronos Name', how='left')
    chosen=chosen.rename(columns={'Payslip Name':'Chosen Payslip Name','pair_count':'occurrences'})

    # SourceSheet list only for the chosen pair
    if 'SourceSheet' in df.columns:
        df2=df.merge(chosen[['Kronos Name','Chosen Payslip Name']], left_on=['Kronos Name','Payslip Name'], right_on=['Kronos Name','Chosen Payslip Name'], how='inner')
        sheets=df2.groupby('Kronos Name')['SourceSheet'].apply(lambda s: '; '.join(sorted(set([str(x) for x in s if pd.notna(x)])))).reset_index(name='SourceSheet')
        chosen=chosen.merge(sheets, on='Kronos Name', how='left')
    else:
        chosen['SourceSheet']=''

    out=chosen[['Kronos Name','Chosen Payslip Name','SourceSheet','occurrences','n_payslip_options','alt_payslip_names']].copy()
    out=out.rename(columns={'Chosen Payslip Name':'Payslip Name'})
    return out


def build_mapping_from_workbook(wb_bytes: bytes) -> pd.DataFrame:
    workbook = load_workbook(BytesIO(wb_bytes), data_only=True)
    rows=[]
    for ws in workbook.worksheets:
        data=list(ws.values)
        if not data or len(data)<2:
            continue
        header_row=None
        header=None
        for i,row in enumerate(data[:80]):
            cells=[str(c).strip() if c is not None else '' for c in row]
            low=[c.lower() for c in cells]
            if all(any(req in c for c in low) for req in REQUIRED):
                header_row=i; header=cells; break
        if header_row is None:
            continue
        df=pd.DataFrame(data[header_row+1:], columns=header)
        df.columns=[re.sub(r'\s+',' ',str(c)).strip() for c in df.columns]
        def find_col(token):
            for c in df.columns:
                if token in str(c).lower():
                    return c
            return None
        c_k=find_col('kronos name') or find_col('kronos')
        c_p=find_col('payslip name') or find_col('payslip') or find_col('payroll')
        c_m=find_col('measure type') or find_col('paycode type')
        cols=[c_k,c_p]+([c_m] if c_m else [])
        sub=df[cols].copy()
        sub.columns=['Kronos Name','Payslip Name']+(['Measure Type'] if c_m else [])
        sub['SourceSheet']=ws.title
        rows.append(sub)

    mapping=pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()
    mapping=_strict_dedupe(mapping)
    return mapping


def load_mapping(uploaded_file) -> pd.DataFrame:
    name=uploaded_file.name.lower()
    if name.endswith('.xlsx'):
        return build_mapping_from_workbook(uploaded_file.getvalue())
    # CSV path: if contains Kronos Name/Payslip Name, apply strict dedupe too
    df=pd.read_csv(uploaded_file)
    if set(['Kronos Name','Payslip Name']).issubset(df.columns):
        if 'SourceSheet' not in df.columns:
            df['SourceSheet']=''
        df=_strict_dedupe(df[['Kronos Name','Payslip Name','SourceSheet']])
    return df
