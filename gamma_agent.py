
from tpv_core import reconcile_simple

class GammaAgent:
    NAME='GAMMA'
    def validate(self, ukg_canon, payroll_canon, mapping_dict, qty_tolerance=0.01, money_tolerance=0.01):
        return reconcile_simple(ukg_canon, payroll_canon, mapping_dict, qty_tolerance, money_tolerance)
