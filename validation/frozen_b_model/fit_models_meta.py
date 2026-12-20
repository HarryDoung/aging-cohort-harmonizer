"""Fit corrected cohort cloglog models, household-clustered SEs and REML meta."""
import os
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
os.environ.setdefault('OMP_NUM_THREADS', '1')
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy.optimize import minimize_scalar
from scipy.stats import t
from common import Z975

DERIVED = Path(os.environ.get('CMM_DERIVED_DIR', str(ROOT / 'derived')))
OUT = Path(os.environ.get('CMM_MODEL_OUT_DIR', str(ROOT / 'output' / 'models')))
OUT.mkdir(parents=True, exist_ok=True)
OUTCOMES = ['event_adl', 'event_death', 'event_adl_or_death']
ORDERED = ['DM->CVD', 'CVD->DM']
BASELINE_SETTINGS = ['collapse_2plus', 'per_cohort', 'quadratic_time']
MIN_TOTAL_EVENTS = 10
MIN_GROUP_EVENTS = 5
MIN_EVENTS_PER_PARAMETER = 5
COVARIATES = ['onset_age', 'sex', 'education', 'hypertension_pre_onset',
              'bmi_pre_onset', 'smoking_pre_onset']
SPECS = {
    'incident_core': ('incident', False, False),
    'incident_full_cc': ('incident', True, False),
    'all_history_core': ('all', False, False),
    'incident_core_gap4': ('incident', False, True),
}


def risk_set(person, intervals, outcome, specification, complete_cases=True):
    history, full, gap4 = SPECS[specification]
    p = person[person.group.isin(ORDERED)].copy()
    if history == 'incident':
        p = p[p.incident_eligible_common.eq(1)]
    if outcome != 'event_death':
        p = p[p.adl_at_onset.eq(0)]
    p = p.drop(columns=['event_adl', 'event_death', 'adl_event_wave'], errors='ignore')
    d = intervals.merge(p, on=['cohort', 'id', 'group'], how='inner', validate='many_to_one')
    d = d.sort_values(['cohort', 'id', 'interval']).copy()
    if outcome in ['event_death', 'event_adl_or_death']:
        d = d[d.wave <= d.death_followup_end_wave].copy()
    if outcome != 'event_death':
        d = d[d.adl_followup_valid]
        # A structurally unavailable wave supplies no observed disability outcome.
        d = d[d.adl_state.notna() | d.event_death.eq(1)].copy()
        starts = d.groupby(['cohort', 'id']).year.shift().fillna(d.onset_year)
        d['interval_years'] = d.year - starts
    if gap4:
        large = d.interval_years.gt(4)
        crossed = large.groupby([d.cohort, d.id]).cumsum()
        d = d[crossed.eq(0)].copy()
    stop = d.event_death.eq(1) if outcome == 'event_death' else (
        d.event_adl.eq(1) | d.event_death.eq(1))
    prior_stop = stop.groupby([d.cohort, d.id]).cumsum() - stop.astype(int)
    d = d[prior_stop.eq(0)].copy()
    d['exposure'] = d.group.eq('DM->CVD').astype(float)
    required = ['onset_age', 'sex', 'education', 'household_id']
    if history == 'incident':
        required += ['first_disease_duration_years']
    else:
        required += ['first_report_gap_years']
    if full:
        required += COVARIATES[3:]
    if complete_cases:
        d = d.dropna(subset=required)
    return d[d.interval_years.gt(0)].copy()


def interval_categories(d, outcome, setting):
    if setting == 'collapse_2plus':
        return np.where(d.interval.astype(int).eq(1), '1', '2+')
    raw = np.select([d.interval.astype(int).eq(1), d.interval.astype(int).eq(2),
                     d.interval.astype(int).eq(3)], ['1','2','3'], default='4+')
    counts = d.assign(category=raw).groupby('category')[outcome].sum().to_dict()
    groups = [[label] for label in ['1', '2', '3', '4+'] if label in counts]
    while len(groups)>1:
        idx=next((i for i,g in enumerate(groups) if sum(counts[x] for x in g)==0),None)
        if idx is None:
            break
        if idx==0:
            groups[1]=groups[0]+groups[1]
            groups.pop(0)
        else:
            groups[idx-1]+=groups[idx]
            groups.pop(idx)
    lookup = {}
    for group in groups:
        label = group[0]
        if len(group) > 1:
            label = f'{label}+' if group[-1] == '4+' else f'{label}-{group[-1]}'
        lookup.update(dict.fromkeys(group, label))
    return np.array([lookup[value] for value in raw], dtype=object)


def share_region(country):
    regions = {
        'North Europe': {13, 18, 30, 35, 48, 55, 57},
        'West Europe': {11, 12, 14, 17, 20, 23, 31},
        'South Europe': {15, 16, 19, 33, 34, 47, 53, 59},
        'East Europe': {28, 29, 32, 51, 61, 63},
        'Outside Europe (Israel)': {25},
    }
    lookup = {code: region for region, codes in regions.items() for code in codes}
    return country.map(lookup).fillna('Unmapped')


def design(d, outcome, specification, baseline_setting):
    history, full, _ = SPECS[specification]
    x = d[['exposure', 'sex']].astype(float).copy()
    x['age10'] = d.onset_age / 10
    x['duration10'] = d[
        'first_disease_duration_years' if history == 'incident' else 'first_report_gap_years'] / 10
    if history != 'incident':
        x['prevalent_at_entry'] = d.first_disease_history.eq('prevalent_at_entry').astype(float)
        x['entry_status_unknown'] = d.first_disease_history.eq('entry_status_unknown').astype(float)
    if full:
        x['hypertension'] = d.hypertension_pre_onset
        x['bmi5'] = d.bmi_pre_onset / 5
        x['current_smoking'] = d.smoking_pre_onset
    categorical = pd.DataFrame({'education': d.education.astype(int).astype(str)}, index=d.index)
    if baseline_setting == 'quadratic_time':
        years = d.year - d.onset_year - d.interval_years / 2
        x['followup_years10']=years/10
        x['followup_years10_sq']=(years/10)**2
    else:
        categories=interval_categories(d,outcome,baseline_setting)
        categorical['interval']=categories
    if d.cohort.iloc[0] == 'SHARE':
        if os.environ.get('CMM_SHARE_REGION', '1') == '1':
            categorical['region'] = share_region(d.country).astype(str)
        else:
            categorical['country'] = d.country.astype(str)
    x = pd.concat([x, pd.get_dummies(categorical, drop_first=True, dtype=float)], axis=1)
    x = x.loc[:, x.nunique() > 1]
    return sm.add_constant(x.astype(float), has_constant='add')


def estimability(d, outcome, x):
    if d.empty:
        return dict(events=0, parameters=0, dm_to_cvd_events=0, cvd_to_dm_events=0,
                    events_per_parameter=np.nan, estimable=False, reason='empty risk set')
    event_counts = d.groupby('exposure')[outcome].sum()
    dm_events=int(event_counts.get(1.,0))
    cvd_events=int(event_counts.get(0.,0))
    total=int(d[outcome].sum())
    x = x.loc[:, x.abs().sum(axis=0).gt(0)]
    parameters=int(len(x.columns))
    epv=total/parameters if parameters else np.nan
    reasons=[]
    if total<MIN_TOTAL_EVENTS: reasons.append(f'total events < {MIN_TOTAL_EVENTS}')
    if dm_events<MIN_GROUP_EVENTS: reasons.append(f'DM->CVD events < {MIN_GROUP_EVENTS}')
    if cvd_events<MIN_GROUP_EVENTS: reasons.append(f'CVD->DM events < {MIN_GROUP_EVENTS}')
    if epv<MIN_EVENTS_PER_PARAMETER: reasons.append(f'events per parameter < {MIN_EVENTS_PER_PARAMETER}')
    if np.linalg.matrix_rank(x.to_numpy()) < parameters:
        reasons.append('rank-deficient design')
    if 'exposure' not in x:
        reasons.append('no exposure variation')
    return dict(events=total,parameters=parameters,dm_to_cvd_events=dm_events,
                cvd_to_dm_events=cvd_events,events_per_parameter=epv,
                estimable=not reasons,reason='; '.join(reasons) if reasons else '')


def fit_one(d, outcome, x, offset_shift=0):
    model = sm.GLM(
        d[outcome].to_numpy(float), x,
        family=sm.families.Binomial(link=sm.families.links.CLogLog()),
        offset=np.log(d.interval_years.to_numpy(float)) + offset_shift)
    result = model.fit(
        maxiter=200, cov_type='cluster',
        cov_kwds={'groups': d.household_id.astype(str).to_numpy(), 'use_correction': True})
    if not result.converged or not np.isfinite(result.params).all():
        raise ValueError('Model did not converge to a finite exposure estimate')
    beta = float(result.params['exposure'])
    se = float(result.bse['exposure'])
    if not np.isfinite(se) or se <= 0 or abs(beta)>10:
        raise ValueError('Unstable exposure coefficient or clustered variance')
    row = dict(beta=beta, se=se,
               hr=np.exp(beta), ci_low=np.exp(beta-Z975*se), ci_high=np.exp(beta+Z975*se),
               p_value=float(result.pvalues['exposure']), status='ok',
               converged=True, log_likelihood=result.llf)
    return row, result


def random_effects(g):
    g = g[g.status.eq('ok')]
    summary = dict(k=len(g), included_cohorts='|'.join(sorted(g.cohort)),
                   included_events=int(g.events.sum()), status='ok')
    if len(g) < 2:
        return dict(summary, status='insufficient_cohorts')
    y = g.beta.to_numpy(float)
    v = g.se.to_numpy(float)**2
    w = 1/v
    fixed = np.sum(w*y)/np.sum(w)
    q = np.sum(w*(y-fixed)**2)
    df = len(y)-1
    def restricted_nll(tau2):
        weight = 1/(v+tau2)
        mu = np.sum(weight*y)/np.sum(weight)
        return .5*(np.log(v+tau2).sum()+np.log(weight.sum())+np.sum(weight*(y-mu)**2))
    upper = max(1., float(np.var(y))*10)
    optimum = minimize_scalar(restricted_nll, bounds=(0, upper), method='bounded')
    tau2 = float(optimum.x) if optimum.fun < restricted_nll(0) else 0.
    wr = 1/(v+tau2)
    beta = np.sum(wr*y)/np.sum(wr)
    se = np.sqrt(1/np.sum(wr))
    hk_se = se*np.sqrt(max(1., np.sum(wr*(y-beta)**2)/df))
    crit = t.ppf(.975, df)
    pred = t.ppf(.975, len(y)-2)*np.sqrt(tau2+se**2) if len(y)>2 else np.nan
    return dict(summary, beta=beta, se=se, hr=np.exp(beta),
                ci_low=np.exp(beta-crit*hk_se), ci_high=np.exp(beta+crit*hk_se),
                ci_method='REML, modified Hartung-Knapp',
                prediction_low=np.exp(beta-pred), prediction_high=np.exp(beta+pred),
                tau2=tau2, Q=q, I2_percent=max(0, (q-df)/q*100) if q else 0.)


def cumulative_incidence(d):
    """Unadjusted grouped Aalen–Johansen estimates, with deaths as competing events."""
    rows = []
    for (cohort, group), risk in d.groupby(['cohort', 'group']):
        endpoints=[]
        for _, participant in risk.sort_values('interval').groupby('id'):
            events=participant[participant.event_adl.eq(1)|participant.event_death.eq(1)]
            terminal=events.iloc[0] if len(events) else participant.iloc[-1]
            death_event = int(terminal.event_death)
            adl_event = int(terminal.event_adl and not death_event)
            endpoints.append(dict(time=terminal.year-terminal.onset_year,
                                  event_adl=adl_event,
                                  event_death=death_event))
        final=pd.DataFrame(endpoints)
        survival, adl_cif, death_cif = 1., 0., 0.
        for time in sorted(final.time.unique()):
            at_risk=int((final.time>=time).sum())
            at_time=final[final.time==time]
            adl=int(at_time.event_adl.sum()); death=int(at_time.event_death.sum())
            censored=len(at_time)-adl-death
            adl_cif += survival*adl/at_risk
            death_cif += survival*death/at_risk
            survival *= 1-(adl+death)/at_risk
            rows.append(dict(cohort=cohort, group=group, elapsed_nominal_years=time,
                             at_risk=at_risk, adl_events=adl, competing_deaths=death,
                             censored=censored, adl_cif=adl_cif,
                             death_cif=death_cif, event_free_survival=survival,
                             followup_note=('ELSA restricted through wave 6 because later death ascertainment is incomplete'
                                            if cohort=='ELSA' else '')))
    return pd.DataFrame(rows)



def save(name, rows):
    pd.DataFrame(rows).to_csv(OUT / f'{name}.csv', index=False, encoding='utf-8-sig')


def pooled_results(fits):
    return pd.DataFrame([
        dict(specification=specification, outcome=outcome, **random_effects(g))
        for (specification, outcome), g in fits.groupby(['specification', 'outcome'])
    ])


def leave_one_cohort_out_meta(main_fits, cohorts, specifications):
    """Build leave-one-cohort-out rows while preserving an empty schema."""
    core_fits = main_fits[main_fits.specification.isin(specifications)]
    rows = []
    for excluded in cohorts:
        remaining = pooled_results(core_fits[core_fits.cohort != excluded])
        if not remaining.empty:
            rows.append(remaining.assign(excluded_cohort=excluded))
    if rows:
        return pd.concat(rows, ignore_index=True)
    return pd.DataFrame(columns=[*core_fits.columns, "excluded_cohort"])


def meta_schema(frame):
    """Keep empty or insufficient-cohort meta tables pivotable."""
    columns = ['specification', 'outcome', 'status', 'hr', 'ci_low', 'ci_high',
               'tau2', 'I2_percent', 'prediction_low', 'prediction_high',
               'included_cohorts', 'k']
    frame = frame.copy()
    for column in columns:
        if column not in frame:
            frame[column] = np.nan
    return frame


def main():
    p = pd.read_csv(DERIVED/'person/cmm_person_level.csv', dtype={'id': str, 'household_id': str})
    intervals = pd.read_csv(DERIVED/'person_wave/cmm_person_wave.csv', dtype={'id': str})
    cohorts = sorted(p.cohort.unique())
    core = ['incident_core', 'all_history_core']
    primary = BASELINE_SETTINGS[0]
    results, counts, checks, diagnostics, bins = [], [], [], [], []
    for specification in SPECS:
        settings = BASELINE_SETTINGS if specification in core else [primary]
        for outcome in OUTCOMES:
            risk = risk_set(p, intervals, outcome, specification)
            for cohort in cohorts:
                d = risk[risk.cohort == cohort]
                base = dict(specification=specification, outcome=outcome, cohort=cohort)
                for group in ORDERED:
                    g = d[d.group == group]
                    counts.append(dict(base, group=group, n=g.id.nunique(), intervals=len(g),
                                       events=int(g[outcome].sum())))
                for setting in settings:
                    x = design(d, outcome, specification, setting) if len(d) else pd.DataFrame()
                    diag = estimability(d, outcome, x)
                    row = dict(base, baseline_setting=setting, n_people=d.id.nunique(),
                               n_intervals=len(d), n_households=d.household_id.nunique(),
                               parameter_count=diag['parameters'], events=diag['events'])
                    if setting != 'quadratic_time' and len(d):
                        categorized = d.assign(interval_category=interval_categories(d, outcome, setting))
                        for (group, category), g in categorized.groupby(['group', 'interval_category']):
                            bins.append(dict(base, baseline_setting=setting, group=group,
                                             interval_category=category, n=len(g), events=int(g[outcome].sum())))
                    if diag['estimable']:
                        try:
                            estimate, fit = fit_one(d, outcome, x)
                            row.update(estimate)
                        except (ValueError, np.linalg.LinAlgError) as exc:
                            row.update(status='not_estimable', error=str(exc))
                    else:
                        row.update(status='not_estimable', error=diag['reason'])
                    if row['status'] == 'ok':
                        shifted, shifted_fit = fit_one(d, outcome, x, offset_shift=np.log(2))
                        beta_delta = abs(row['beta'] - shifted['beta'])
                        intercept_delta = float(shifted_fit.params['const'] - fit.params['const'])
                        passed = beta_delta < 1e-7 and abs(intercept_delta + np.log(2)) < 1e-7
                        checks.append(dict(base, baseline_setting=setting, beta_delta=beta_delta,
                                           intercept_delta=intercept_delta, passed=passed))
                    diagnostics.append(dict(base, baseline_setting=setting, n_people=row['n_people'],
                                            n_intervals=len(d), **diag, status=row['status'],
                                            final_reason=row.get('error', '')))
                    results.append(row)
    if not checks or not all(row['passed'] for row in checks):
        raise AssertionError('Offset invariance failed')

    fits = pd.DataFrame(results)
    main_fits = fits[fits.baseline_setting == primary]
    sensitivity = fits[fits.baseline_setting != primary]
    save('cohort_cloglog_estimates', main_fits)
    save('baseline_sensitivity_cohort_models', sensitivity)
    save('model_group_counts', counts)
    save('model_estimability', diagnostics)
    bin_table = pd.DataFrame(bins)
    save('interval_category_events', bin_table[bin_table.baseline_setting == primary])
    save('per_cohort_interval_merges', bin_table[bin_table.baseline_setting == 'per_cohort'])
    save('offset_invariance', checks)

    main_meta = meta_schema(pooled_results(main_fits))
    save('random_effects_meta', main_meta)
    sensitivity_meta = pd.concat([
        meta_schema(pooled_results(sensitivity[sensitivity.baseline_setting == setting])).assign(baseline_setting=setting)
        for setting in BASELINE_SETTINGS[1:]
    ], ignore_index=True)
    save('baseline_sensitivity_meta', sensitivity_meta)
    comparison = pd.concat([
        main_meta[main_meta.specification.isin(core)].assign(baseline_setting=primary),
        sensitivity_meta,
    ], ignore_index=True)
    metrics = ['hr', 'ci_low', 'ci_high', 'k', 'I2_percent', 'prediction_low', 'prediction_high',
               'included_cohorts', 'status']
    if comparison.empty:
        wide = pd.DataFrame(columns=['specification', 'outcome'])
    else:
        wide = comparison.pivot(index=['specification', 'outcome'], columns='baseline_setting', values=metrics)
        wide.columns = ['_'.join(column) for column in wide.columns]
        wide = wide.reset_index()
        for setting in BASELINE_SETTINGS:
            for metric in metrics:
                column = f'{metric}_{setting}'
                if column not in wide:
                    wide[column] = np.nan
        for setting in BASELINE_SETTINGS[1:]:
            delta = wide[f'hr_{setting}'] - wide[f'hr_{primary}']
            wide[f'hr_change_{setting}'] = delta
            wide[f'abs_hr_change_over_0_03_{setting}'] = delta.abs().gt(.03).where(delta.notna())
            wide[f'cohort_set_changed_{setting}'] = (
                wide[f'included_cohorts_{setting}'] != wide[f'included_cohorts_{primary}'])
    save('baseline_sensitivity_meta_parallel', wide)

    leave_one_out = leave_one_cohort_out_meta(main_fits, cohorts, core)
    save('leave_one_cohort_out_meta', leave_one_out)
    save('incident_death_meta_excluding_elsa', leave_one_out[
        (leave_one_out.specification == 'incident_core') &
        (leave_one_out.outcome == 'event_death') & (leave_one_out.excluded_cohort == 'ELSA')])
    save('composite_meta_excluding_elsa', pooled_results(
        main_fits[(main_fits.outcome == 'event_adl_or_death') & (main_fits.cohort != 'ELSA')]))

    adl_risk = risk_set(p, intervals, 'event_adl', 'incident_core', complete_cases=False)
    descriptive = adl_risk[(adl_risk.cohort != 'ELSA') |
                            (adl_risk.wave <= adl_risk.death_followup_end_wave)]
    save('adl_cumulative_incidence', cumulative_incidence(descriptive))


if __name__ == '__main__':
    main()
