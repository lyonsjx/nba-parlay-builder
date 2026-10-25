"""Evidence assessment only. This module cannot fit, promote or deploy a model."""
def assess(model_id,performance,drift,*,coverage=0,quote_count=0,integrity=True,complete=True,six_seven=None,historical=None):
    n=performance.get('n',0);blocks=performance.get('blocks') or 0
    reasons=[];missing=[]
    if not integrity:reasons.append('Model/source integrity failed; investigate before any model research')
    if not complete:missing.append('Finish the bounded archive evaluation backlog')
    if n<30:missing.append(f'{max(0,30-n)} further nonduplicated scored records to reach the inherited 30-record score floor')
    if blocks<12:missing.append(f'{max(0,12-blocks)} further effective overlap blocks to reach the drift investigation floor')
    if not performance.get('games'):missing.append('Confirmed final NBA outcomes')
    sufficient=not missing and integrity and drift.get('enoughIndependentEvidence',False)
    if not integrity:state='Investigate performance'
    elif drift.get('status')=='Watch' and complete:state='Investigate performance';reasons.append('Descriptive deterioration warrants investigation; overlapping outcomes still prevent a strong retraining conclusion')
    elif not sufficient:state='Insufficient evidence'
    elif drift['status']=='Drift detected':state='Candidate retraining justified';reasons.append('Grouped deterioration evidence exceeded a predeclared material margin; human review and a new candidate study are justified')
    elif drift['status']=='Watch':state='Investigate performance';reasons.append('Possible deterioration/composition shift needs diagnosis before a candidate fit')
    else:state='Continue collecting';reasons.append('Adequate rolling evidence shows no material deterioration; volume alone does not justify fitting')
    if quote_count==0:reasons.append('No valid exact quotes: predictive accuracy can be studied, but pricing/EV research remains unsupported')
    return {'modelId':model_id,'recommendation':state,'evidence':performance,'historicalReference':historical,'driftStatus':drift['status'],'coverage':coverage,'actualQuoteCount':quote_count,'sixSevenLegEvidence':six_seven,'reasons':reasons,'remainingEvidenceRequirements':missing,'automaticallyRetrained':False,'productionReplacementAllowed':False,'rationale':'Volume is necessary but not sufficient. Candidate work needs complete data, integrity, enough conservative overlap blocks and material grouped deterioration. Floors and their rationale are defined in the drift policy; pricing evidence is a separate research axis.'}
