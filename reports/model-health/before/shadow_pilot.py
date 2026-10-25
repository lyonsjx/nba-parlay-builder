"""Prospective research adapters. Frozen transforms and production stay unchanged."""
from pathlib import Path
import hashlib
import json
import math
from betlog import instant
from shadow_models import FrozenDependency,EXPECTED_HASH,ROOT,digest
from shadow_support import support as original_support
from expanded_features import context_leg,features,FEATURE_NAMES,support as expanded_support,VERSION
from expanded_model import load,predict,MODEL_ID
from expanded_settings import SETTINGS

PILOT_ID='three-model-prospective-v1'
POLICY_VERSION='support-first-v1'
POLICY_HASH='005f442025358e51d7471c618bf5a5c8f33f18d6737e3b7b591911cfe68a4d50'
EXPANDED_HASH='3bf9713c2a2d0f808d76eb4d2a40d7c29f190e5702c2efc330226fa55e8318e0'
OUT=ROOT/'reports/shadow-validation/three-model-pilot'
IDS={'A':'independence-baseline-v1','B':'historical-dependency-v1','C':MODEL_ID,'H':'hybrid-dependency-v1'}
HASHES={'B':EXPECTED_HASH,'C':EXPANDED_HASH}


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def numerical(result):
    p=result.get('probability')
    return result.get('status')=='available' and isinstance(p,(float,int)) and not isinstance(p,bool) and math.isfinite(p) and 0<=p<=1

def usable(result):return numerical(result) and result.get('support',{}).get('status')=='supported'


def expanded_feature(row,current,prior,now,reference):
    """Same timestamped cached history as original B; no requests or imputation."""
    try:
        value=context_leg(row,current,prior,now)
        return {'available':True,'leg':value,'provenance':reference.get('provenance',[]),'featureVersion':VERSION}
    except (ValueError,KeyError,TypeError,ArithmeticError) as error:
        return {'available':False,'reason':str(error),'featureVersion':VERSION,'provenance':reference.get('provenance',[])}


def hybrid(a,b,c):
    """Frozen order; never looks at magnitudes, quotes or realized outcomes."""
    if usable(b):selected,reason='B','original_supported_and_valid'
    elif usable(c):selected,reason='C','original_not_usable_expanded_supported_and_valid'
    else:selected,reason='A','neither_dependency_usable_independence_fallback'
    chosen={'A':a,'B':b,'C':c}[selected]
    return {'modelId':IDS['H'],'status':'available' if numerical(chosen) else 'unavailable',
        'probability':chosen.get('probability') if numerical(chosen) else None,
        'support':{'status':'supported' if numerical(chosen) else 'unverified','scope':'predefined strategy; dependency support is recorded separately'},
        'selectedModel':IDS[selected],'selectedKey':selected,'selectionReason':reason,
        'originalSupport':b.get('support'),'expandedSupport':c.get('support'),
        'originalUnavailableReason':b.get('reason'),'expandedUnavailableReason':c.get('reason'),
        'fallback':selected=='A','policyVersion':POLICY_VERSION,'policySha256':POLICY_HASH,
        'artifactSha256':None,'modelArtifactHashes':HASHES,'researchOnly':True}


class ProspectiveModels:
    def __init__(self,original_path=None,expanded_path=None):
        self.errors={};self.original=None;self.expanded=None
        if sha(OUT/'hybrid-policy.json')!=POLICY_HASH:raise ValueError('hybrid_policy_integrity_failure')
        try:
            self.original=FrozenDependency() if original_path is None else FrozenDependency(original_path)
            m=self.original.model
            if m.get('modelId')!=IDS['B']:raise ValueError('original_artifact_version_mismatch')
            pinned={'joint_models.py':'b10ec617330896a5b61efb1d88218ed2e67f8d4f5ce099be6d03dcb9bd51bcc6',
                'joint_data.py':'55d75725ec0561843a14340707bb20ddd369cafadd99618468c020a6eb2d6353',
                'recommendations.py':'67732bd5f9753a1bc173a7bafd3a39605674cd7d67dc3937313356a9205ca6cd',
                'shadow_support.py':'c5b4ac5f4ba7c8ddefdb76f6edd125047480df578c1accca694c9945f8269e0b'}
            for name,expected in pinned.items():
                if sha(ROOT/name)!=expected:raise ValueError('original_computation_integrity_failure: '+name)
        except Exception as error:self.original=None;self.errors['B']=str(error)
        try:
            self.expanded=load(expanded_path or ROOT/'reports/joint-probability-expanded/historical-dependency-expanded-v1.json',EXPANDED_HASH)
            for name,expected in self.expanded['trainingMetadata']['sourceHashes'].items():
                if sha(ROOT/name)!=expected:raise ValueError('expanded_computation_integrity_failure: '+name)
        except Exception as error:self.expanded=None;self.errors['C']=str(error)

    def marker(self,now):
        # Deployment freezes the real collection start. Tests can supply isolated
        # temporary activation; no endpoint can request a backdated activation.
        if not (OUT/'activation.json').exists():return None
        activation=json.loads((OUT/'activation.json').read_text())
        if activation['pilotId']!=PILOT_ID or activation['policySha256']!=POLICY_HASH:raise ValueError('pilot_activation_integrity_failure')
        if instant(activation['collectionStartedAt'])>now:return None
        return {'pilotId':PILOT_ID,'policyVersion':POLICY_VERSION,'policySha256':POLICY_HASH,
                'collectionStartedAt':activation['collectionStartedAt'],'artifactHashes':HASHES}

    def predictions(self,legs,context,independent):
        a={'modelId':IDS['A'],'status':'available','probability':independent,'artifactSha256':None,'support':{'status':'supported'},'inDomain':True}
        if not numerical(a):a.update(status='unavailable',probability=None,support={'status':'unverified'},reason='invalid_marginals')
        original=context['features'];expanded=context.get('expandedFeatures',{})
        bs=original_support(legs,original)
        missing_b=sorted({original.get(l['key'],{}).get('reason','feature_missing') for l in legs if not original.get(l['key'],{}).get('available')})
        b={'modelId':IDS['B'],'artifactSha256':EXPECTED_HASH if self.original is not None else None,'expectedArtifactSha256':EXPECTED_HASH,
            'status':'unavailable','probability':None,'inDomain':False,'support':bs,'missingFeatures':missing_b}
        if self.original is None:b.update(reason='artifact_integrity_failure',detail=self.errors.get('B'))
        elif bs['status']!='supported':b.update(reason='historical_support_exclusion' if bs['status']=='out_of_support' else 'historical_support_unverified')
        else:
            try:b.update(self.original.predict(legs,original))
            except Exception as error:b.update(reason='model_evaluation_failed',detail=str(error))
            if not numerical(b):b.update(status='unavailable',probability=None,inDomain=False,reason=b.get('reason','invalid_model_prediction'))
        missing_c=sorted({expanded.get(l['key'],{}).get('reason','expanded_context_missing') for l in legs if not expanded.get(l['key'],{}).get('available')})
        model_legs=[expanded[l['key']]['leg'] for l in legs] if not missing_c else []
        reasons=expanded_support(model_legs,SETTINGS['targets']) if not missing_c else []
        cs={'status':'unverified' if missing_c else 'out_of_support' if reasons else 'supported','policyVersion':VERSION,'reasons':reasons}
        c={'modelId':IDS['C'],'artifactSha256':EXPANDED_HASH if self.expanded is not None else None,'expectedArtifactSha256':EXPANDED_HASH,
            'featureVersion':VERSION,'status':'unavailable','probability':None,'inDomain':False,'support':cs,'missingFeatures':missing_c}
        if self.expanded is None:c.update(reason='artifact_integrity_failure',detail=self.errors.get('C'))
        elif missing_c:c.update(reason='required_live_features_unavailable',details=missing_c)
        elif reasons:c.update(reason='historical_support_exclusion')
        else:
            try:
                for row,l in zip(legs,model_legs):
                    if any(str(row.get(k))!=str(l.get(k)) for k in ('gameId','playerId','team','metric','threshold')) or abs(row['recommendation']['estimatedHit']/100-l['probability'])>1e-12:
                        raise ValueError('expanded_feature_contract_or_marginal_mismatch')
                result=predict(self.expanded,model_legs)
                c.update(result,validationStatus='prospective research only; no production use',inDomain=True,
                    featureNames=list(FEATURE_NAMES),featureVector=features(model_legs).tolist(),modelLegs=model_legs)
                if not numerical(c):c.update(status='unavailable',probability=None,inDomain=False,reason='model_evaluation_failed')
            except Exception as error:c.update(reason='model_evaluation_failed',detail=str(error))
        # Every model is tied to the identical contracts, marginals and saved
        # context. The shared prediction timestamp is added after hashing.
        snapshot=digest({'legs':legs,'features':{l['key']:original.get(l['key']) for l in legs},'expandedFeatures':{l['key']:expanded.get(l['key']) for l in legs}})
        models={'A':a,'B':b,'C':c,'H':hybrid(a,b,c)}
        for result in models.values():result['snapshotSha256']=snapshot
        return models
