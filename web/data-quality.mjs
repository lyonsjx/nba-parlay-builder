export const QUALITY_LABELS=Object.freeze({healthy:'Healthy',degraded:'Degraded',incomplete:'Incomplete',unavailable:'Unavailable',unknown:'Unknown'});
export function qualityView(value,now=Date.now()){
 const stamp=Date.parse(value?.generatedAt),stale=!Number.isFinite(stamp)||now-stamp>180000||stamp>now+120000;
 const status=stale||!Object.hasOwn(QUALITY_LABELS,value?.status)?'unknown':value.status;
 const checks=Array.isArray(value?.checks)?value.checks:[];
 return {status,label:QUALITY_LABELS[status],checks,attention:checks.filter(c=>c.status!=='healthy').length,stale,message:stale?'Automatic data checks are awaiting a current observation.':value.message||'Automatic data checks are running.'};
}
