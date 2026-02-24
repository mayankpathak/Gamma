
import streamlit as st
import pandas as pd
from difflib import SequenceMatcher, get_close_matches

from gamma_agent import GammaAgent
from gamma_normalize import CANON_UKG, CANON_PAYROLL, auto_map, SYN_UKG, SYN_PAYROLL, normalize_ukg, normalize_payroll
from gamma_mapping import load_mapping
from gamma_utils import sanitize_mapping_df, detect_mapping_columns_semantic, normalize_code, normalize_key, compact_key, strip_oracle_prefix

st.set_page_config(page_title='GAMMA – Payroll Validation Dashboard (Strict Dedup)', layout='wide')
st.title('🧠 GAMMA – Payroll Validation Dashboard (Strict Dedup)')

agent = GammaAgent()

st.sidebar.header('Controls')
opt_guardrail = st.sidebar.checkbox('Option 1: Guardrail (block run if Payroll Employee ID is blank)', value=True)
opt_downloads = st.sidebar.checkbox('Option 2: Downloads (canonical extracts + mapping)', value=True)
step = st.sidebar.radio('Step', ['1) Standardize Extracts', '2) Load Mapping', '3) Run & Dashboard'])

for k in ['ukg_canon','pay_canon','map_df','map_cols','invalid_map','assistant_df','mapping_dict']:
    if k not in st.session_state:
        st.session_state[k]=None


def mapping_health(ukg: pd.DataFrame, pay: pd.DataFrame, mapping_dict: dict):
    ukg_codes=set(ukg['Pay code'].dropna().astype(str).map(normalize_code))
    pay_codes=set(pay['Pay code'].dropna().astype(str).map(normalize_code))
    mapped=[]; missing=[]
    for c in ukg_codes:
        tgt=mapping_dict.get(c,'')
        if tgt and tgt in pay_codes:
            mapped.append((c,tgt,'direct'))
        else:
            missing.append((c,tgt))
    coverage=len(mapped)/max(1,len(ukg_codes))
    return coverage, pd.DataFrame(missing, columns=['ukg_paycode','mapped_target_raw']), pd.DataFrame(mapped, columns=['ukg_paycode','payroll_paycode','match_mode'])


def kpi_row(summary: dict):
    c1,c2,c3,c4,c5=st.columns(5)
    c1.metric('Rows checked', summary.get('rows_checked',0))
    c2.metric('Issues found', summary.get('issues_found',0))
    c3.metric('Invalid mapping rows', summary.get('invalid_mapping_rows',0))
    c4.metric('Invalid paycode rows', summary.get('invalid_paycode_rows',0))
    c5.metric('Agent', summary.get('agent',''))


def issue_breakdown_chart(summary: dict):
    bd = summary.get('issue_breakdown', {}) or {}
    if not bd:
        st.info('No issues 🎉')
        return
    df = pd.DataFrame({'issue_type': list(bd.keys()), 'count': list(bd.values())}).sort_values('count', ascending=False)
    st.bar_chart(df.set_index('issue_type'))


if step.startswith('1'):
    st.header('1) Standardize Extracts')
    c1,c2=st.columns(2)
    with c1:
        up=st.file_uploader('Upload UKG extract (CSV/XLSX)', type=['csv','xlsx'], key='ukg_up')
        if up:
            raw=pd.read_excel(up) if up.name.lower().endswith('.xlsx') else pd.read_csv(up)
            auto=auto_map(raw, SYN_UKG)
            opts=['<None>']+[str(c) for c in raw.columns]
            col_map={}
            for c in CANON_UKG:
                pre=auto.get(c)
                col_map[c]=st.selectbox(f'UKG: {c}', opts, index=(opts.index(pre) if pre in opts else 0), key=f'ukg_{c}')
            col_map={k:(None if v=='<None>' else v) for k,v in col_map.items()}
            st.session_state['ukg_canon']=normalize_ukg(raw, col_map=col_map)
            st.dataframe(st.session_state['ukg_canon'].head(300), use_container_width=True)
    with c2:
        up=st.file_uploader('Upload Payslip extract (CSV/XLSX)', type=['csv','xlsx'], key='pay_up')
        if up:
            raw=pd.read_excel(up) if up.name.lower().endswith('.xlsx') else pd.read_csv(up)
            auto=auto_map(raw, SYN_PAYROLL)
            opts=['<None>']+[str(c) for c in raw.columns]
            col_map={}
            for c in CANON_PAYROLL:
                pre=auto.get(c)
                col_map[c]=st.selectbox(f'Payslip: {c}', opts, index=(opts.index(pre) if pre in opts else 0), key=f'pay_{c}')
            col_map={k:(None if v=='<None>' else v) for k,v in col_map.items()}
            st.session_state['pay_canon']=normalize_payroll(raw, col_map=col_map, source_label='Payslip')
            st.dataframe(st.session_state['pay_canon'].head(300), use_container_width=True)

elif step.startswith('2'):
    st.header('2) Load Mapping (STRICT dedupe: 1 row per Kronos Name)')
    up=st.file_uploader('Upload mapping (CSV/XLSX)', type=['csv','xlsx'], key='map_up')
    if up:
        df=load_mapping(up)  # strict dedupe happens inside loader
        df.columns=[str(c).strip() for c in df.columns]
        # after strict dedupe, for legacy mapping we still have Kronos Name + Payslip Name
        if set(['Kronos Name','Payslip Name']).issubset(df.columns):
            clean, invalid = sanitize_mapping_df(df, 'Kronos Name', 'Payslip Name')
            st.session_state['map_df']=clean
            st.session_state['invalid_map']=invalid
            st.session_state['map_cols']=('Kronos Name','Payslip Name')
            st.success(f"Loaded mapping rows (strict dedupe): {len(clean)}")
            st.dataframe(clean.head(300), use_container_width=True)
        else:
            ukg_col, pay_col, notes = detect_mapping_columns_semantic(df)
            st.session_state['map_df']=df
            st.session_state['map_cols']=(ukg_col, pay_col)
            st.success('Mapping file loaded (generic).')
            st.write('\n'.join([f"- {n}" for n in notes]))
            st.dataframe(df.head(300), use_container_width=True)

else:
    st.header('3) Run & Dashboard')
    ukg=st.session_state.get('ukg_canon')
    pay=st.session_state.get('pay_canon')
    mdf=st.session_state.get('map_df')
    mcols=st.session_state.get('map_cols')
    if ukg is None or pay is None or mdf is None or mcols is None:
        st.info('Complete steps 1 and 2 first.')
        st.stop()

    if opt_guardrail and int(pay['Employee ID'].isna().sum())>0:
        st.error('Guardrail triggered: blank Employee ID in payroll canonical.')
        st.stop()

    ukg_col, cand_col = mcols
    mapping_dict={normalize_code(k): normalize_code(v) for k,v in zip(mdf[ukg_col], mdf[cand_col]) if str(k).strip() and str(v).strip()}

    coverage, miss_df, mapped_df = mapping_health(ukg, pay, mapping_dict)
    st.metric('Mapping coverage', f"{coverage*100:.1f}%")

    qty_tol=st.number_input('Quantity tolerance', value=0.01)
    money_tol=st.number_input('Money tolerance', value=0.01)

    if st.button('Run Validation'):
        summary, disc, full, invalid_pay = agent.validate(ukg, pay, mapping_dict, qty_tol, money_tol)
        kpi_row(summary)
        issue_breakdown_chart(summary)
        st.subheader('Discrepancies (includes error_title/error_details)')
        st.dataframe(disc, use_container_width=True)
        if opt_downloads:
            st.download_button('Full reconciliation CSV', full.to_csv(index=False).encode('utf-8'), 'gamma_full_recon.csv','text/csv')
            st.download_button('Discrepancies CSV', disc.to_csv(index=False).encode('utf-8'), 'gamma_discrepancies.csv','text/csv')
