const bookName=book=>book==='fanduel'?'FanDuel':'bet365';
export function boostStatusLines(pending,updates={}){
 return ['fanduel','bet365'].flatMap(book=>{
  const offers=pending.filter(p=>p.book===book);if(!offers.length)return [];
  const update=updates[book],count=offers.length;
  return [`${bookName(book)} · ${count} boost${count===1?'':'s'}: ${update?.message||'Checking player prop prices and boost picks automatically…'}`];
 });
}
