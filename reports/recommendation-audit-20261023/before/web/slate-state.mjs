export function torontoDate(now=Date.now()) {
 return new Intl.DateTimeFormat('en-CA',{timeZone:'America/Toronto',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(now));
}
export function scheduleRefreshDue(slate,lastAttempt,failed=false,now=Date.now()) {
 const retry=failed||slate?.stale||slate?.refreshing||slate?.date!==torontoDate(now);
 return now-lastAttempt>=(retry?60000:300000);
}
