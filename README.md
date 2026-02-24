
# GAMMA – Full Feature Dashboard (Strict Dedup)

**Stricter dedupe implemented:** one mapping row per **Kronos Name**.

When a Kronos Name maps to multiple Payslip Names across different sheets, the tool selects the **most frequent** Payslip Name (mode). It also outputs:
- occurrences
- n_payslip_options
- alt_payslip_names
- SourceSheet (for the chosen mapping)

Run:
python -m pip install -r requirements.txt
python -m streamlit run gamma_app.py
