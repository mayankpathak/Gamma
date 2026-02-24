
import pandas as pd
from gamma_utils import normalize_code, normalize_paycode_for_join, split_invalid_paycodes

# (same tpv_core as previous full feature build with qty mismatch fix + descriptive columns)
# For this strict dedupe zip, tpv_core is identical to the non-strict build.


def _error_title_and_details(r, qty_basis: str):
    it=r['issue_type']
    pc=str(r.get('payslip_paycode','') or r.get('payroll_paycode','') or '').strip() or str(r.get('payslip_paycode_key','')).strip()
    emp=str(r.get('Employee ID','')).strip()
    dt=str(r.get('Date',''))
    if it=='UNMAPPED_PAYCODE':
        return 'Mapping missing: UKG paycode not mapped', f"Employee {emp} on {dt}: UKG paycode(s) '{r.get('ukg_paycode','')}' mapped to <<UNMAPPED>>. Add/confirm mapping to a payslip code."
    if it=='MISSING_IN_PAYROLL':
        return 'Missing in Payroll: UKG has entry, payroll does not', f"Employee {emp} on {dt}: '{pc}' exists in UKG (sum {qty_basis}={r.get('ukg_qty',0):g}) but no matching payroll line was found."
    if it=='EXTRA_IN_PAYROLL':
        return 'Extra in Payroll: payroll has entry, UKG does not', f"Employee {emp} on {dt}: '{pc}' exists in payroll (sum {qty_basis}={r.get('pay_qty',0):g}) but no matching UKG line was found."
    if it=='QTY_MISMATCH':
        return 'Quantity mismatch: same paycode, different quantities', (f"Employee {emp} on {dt}: '{pc}' present in both systems but {qty_basis} differ (UKG {qty_basis}={r.get('ukg_qty',0):g} vs Payroll {qty_basis}={r.get('pay_qty',0):g}; diff={r.get('qty_diff',0):+g}).")
    if it=='WAGES_MISMATCH':
        return 'Wages mismatch: same paycode, different amount ($)', (f"Employee {emp} on {dt}: '{pc}' present in both systems but wages differ (UKG ${r.get('ukg_money',0):g} vs Payroll ${r.get('pay_money',0):g}; diff=${r.get('money_diff',0):+g}).")
    if it=='QTY_AND_WAGES_MISMATCH':
        return 'Quantity & wages mismatch: both differ', (f"Employee {emp} on {dt}: '{pc}' present in both systems but both {qty_basis} and wages differ ({qty_basis}: UKG={r.get('ukg_qty',0):g} vs Payroll={r.get('pay_qty',0):g}; wages: UKG=${r.get('ukg_money',0):g} vs Payroll=${r.get('pay_money',0):g}).")
    if it=='INVALID_PAYCODE':
        return 'Invalid paycode value', f"Employee {emp} on {dt}: paycode value is invalid/blank in source '{r.get('source','')}'."
    return 'Match', f"Employee {emp} on {dt}: '{pc}' matches."


def reconcile_simple(ukg_df: pd.DataFrame, payroll_df: pd.DataFrame, mapping: dict, qty_tolerance: float=0.01, money_tolerance: float=0.01):
    u_valid, u_invalid = split_invalid_paycodes(ukg_df, 'Pay code', 'UKG')
    p_valid, p_invalid = split_invalid_paycodes(payroll_df, 'Pay code', 'PAYROLL')
    invalid_all = pd.concat([u_invalid, p_invalid], ignore_index=True) if (len(u_invalid) or len(p_invalid)) else pd.DataFrame()

    u=u_valid.copy(); p=p_valid.copy()
    u['Employee ID']=u['Employee ID'].astype('string').str.strip()
    p['Employee ID']=p['Employee ID'].astype('string').str.strip()

    u['ukg_paycode']=u['Pay code'].astype(str).map(normalize_code)
    p['payroll_paycode']=p['Pay code'].astype(str).map(normalize_code)

    u['payslip_paycode']=u['ukg_paycode'].map(mapping).fillna('<<UNMAPPED>>')
    u['payslip_paycode_key']=u['payslip_paycode'].map(normalize_paycode_for_join)
    p['payslip_paycode_key']=p['payroll_paycode'].map(normalize_paycode_for_join)

    def infer_type(ukg_pc, ps_pc):
        s=f"{ukg_pc} {ps_pc}".lower()
        return 'ALLOWANCE' if 'allowance' in s else 'TIME'

    u['measure_type']=[infer_type(a,b) for a,b in zip(u['ukg_paycode'], u['payslip_paycode'])]

    u['ukg_qty']=pd.to_numeric(u['Amount'], errors='coerce').fillna(0.0)
    u['ukg_money']=pd.to_numeric(u['Wages'], errors='coerce').fillna(0.0) if 'Wages' in u.columns else 0.0

    p['pay_hours']=pd.to_numeric(p['Hours'], errors='coerce').fillna(0.0) if 'Hours' in p.columns else 0.0
    p['pay_units']=pd.to_numeric(p['Units'], errors='coerce').fillna(0.0) if 'Units' in p.columns else 0.0
    p['pay_money']=pd.to_numeric(p['Amount'], errors='coerce').fillna(0.0) if 'Amount' in p.columns else 0.0

    u_agg=(u.groupby(['Employee ID','Date','payslip_paycode_key'], dropna=False)
           .agg(ukg_paycode=('ukg_paycode', lambda s: ' | '.join(sorted(set(s.dropna())))),
                payslip_paycode=('payslip_paycode', lambda s: ' | '.join(sorted(set(s.dropna())))),
                measure_type=('measure_type', lambda s: 'ALLOWANCE' if 'ALLOWANCE' in set(s) else 'TIME'),
                ukg_qty=('ukg_qty','sum'),
                ukg_money=('ukg_money','sum'),
                ukg_rows=('ukg_paycode','size'))
           .reset_index())

    p_agg=(p.groupby(['Employee ID','Date','payslip_paycode_key'], dropna=False)
           .agg(pay_hours=('pay_hours','sum'),
                pay_units=('pay_units','sum'),
                pay_money=('pay_money','sum'),
                payroll_paycode=('payroll_paycode', lambda s: ' | '.join(sorted(set(s.dropna())))),
                payroll_rows=('payroll_paycode','size'))
           .reset_index())

    merged=pd.merge(u_agg, p_agg, on=['Employee ID','Date','payslip_paycode_key'], how='outer')

    for c in ['ukg_qty','ukg_money','pay_hours','pay_units','pay_money','ukg_rows','payroll_rows']:
        if c not in merged.columns:
            merged[c]=0.0
        merged[c]=merged[c].fillna(0.0)

    merged['ukg_paycode']=merged.get('ukg_paycode','').fillna('')
    merged['payslip_paycode']=merged.get('payslip_paycode','').fillna('')
    merged['payroll_paycode']=merged.get('payroll_paycode','').fillna('')
    merged['measure_type']=merged.get('measure_type','TIME').fillna('TIME')

    merged['Employee ID']=merged['Employee ID'].astype('string')
    merged=merged[merged['Employee ID'].notna()]
    merged=merged[merged['Employee ID'].astype(str).str.strip()!='']

    merged['pay_qty']=merged['pay_hours']
    merged.loc[merged['measure_type']=='ALLOWANCE','pay_qty']=merged.loc[merged['measure_type']=='ALLOWANCE','pay_units']

    merged['qty_diff']=merged['pay_qty']-merged['ukg_qty']
    merged['money_diff']=merged['pay_money']-merged['ukg_money']

    def classify(r):
        if r['payslip_paycode_key']=='<<UNMAPPED>>' or str(r.get('payslip_paycode','')).strip()=='<<UNMAPPED>>':
            return ('UNMAPPED_PAYCODE','ERROR')
        ukg_present = r.get('ukg_rows',0) > 0
        pay_present = r.get('payroll_rows',0) > 0
        qty_mismatch = abs(r['qty_diff'])>qty_tolerance
        money_mismatch = abs(r['money_diff'])>money_tolerance
        if ukg_present and pay_present:
            if qty_mismatch and money_mismatch: return ('QTY_AND_WAGES_MISMATCH','ERROR')
            if qty_mismatch: return ('QTY_MISMATCH','ERROR')
            if money_mismatch: return ('WAGES_MISMATCH','WARNING')
            return ('MATCH','INFO')
        if ukg_present and not pay_present: return ('MISSING_IN_PAYROLL','ERROR')
        if (not ukg_present) and pay_present: return ('EXTRA_IN_PAYROLL','ERROR')
        return ('MATCH','INFO')

    merged[['issue_type','severity']]=merged.apply(lambda r: pd.Series(classify(r)), axis=1)

    def basis(r):
        return 'Units' if r.get('measure_type')=='ALLOWANCE' else 'Hours'

    merged['error_title'], merged['error_details'] = zip(*merged.apply(lambda r: _error_title_and_details(r, basis(r)), axis=1))

    disc = merged[merged['issue_type']!='MATCH'].copy()
    summary={
        'agent':'GAMMA',
        'workflow':'001 Unicode Strip + EmpID Mapping Fix',
        'rows_checked': int(len(merged)),
        'issues_found': int(len(disc)),
        'invalid_mapping_rows': 0,
        'invalid_paycode_rows': int(len(invalid_all)) if invalid_all is not None else 0,
        'issue_breakdown': disc['issue_type'].value_counts().to_dict() if len(disc) else {}
    }

    return summary, disc, merged, invalid_all
