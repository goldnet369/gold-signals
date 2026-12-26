function card(label,val,unit,sub,est){return `<div class="p ${est?'est':''}"><small>${label}</small><b>${val==null?'—':Number(Math.round(val)).toLocaleString('fa-IR')}</b><i>${unit}${sub?' · '+sub:''}</i></div>`}
const J=async u=>{const c=new AbortController();setTimeout(()=>c.abort(),8000);const r=await fetch(u,{signal:c.signal});return r.json()};
const ERR=[];
const SRC=[
 ['والکس',async()=>{const d=await J('https://api.wallex.ir/v1/markets');return parseFloat(d.result.symbols.USDTTMN.stats.lastPrice)}],
 ['نوبیتکس',async()=>{const d=await J('https://api.nobitex.ir/market/stats?srcCurrency=usdt&dstCurrency=rls');return parseFloat(Object.values(d.stats)[0].latest)/10}]
];
async function prices(){
  const $=id=>document.getElementById(id),fa=n=>Number(n).toLocaleString('fa-IR');
  let P=window.__P;
  if(!P){try{const r=await fetch('prices.json?t='+Date.now(),{cache:'no-store'});if(r.ok)P=await r.json()}catch(e){}}
  P=P||{};
  if(!(P.usdt&&P.usdt.irt)){
    for(const [n,f] of SRC){try{const v=await f();if(v>1000){P.usdt={irt:v,src:n+' (زنده)'};P.t=P.t||new Date().toISOString();break}}catch(e){ERR.push(n+': '+(e&&e.message||e))}}
  }
  if(!P.usdt&&!P.ounce){$('prices').innerHTML='<div class="sub" style="grid-column:1/3">منتظر اولین به‌روزرسانی قیمت‌ها</div>';return}
  const ageMin=P.t?Math.round((Date.now()-Date.parse(P.t))/60000):null;
  $('upd').innerHTML=ageMin==null||isNaN(ageMin)?'':`<span class="${ageMin>90?'stale':''}">(${ageMin<1?'همین حالا':fa(ageMin)+' دقیقه پیش'})</span>`;
  const usd=P.usdt&&P.usdt.irt, oz=P.ounce&&P.ounce.usd;
  const dol=P.dollar&&P.dollar.irt, g18r=P.g18&&P.g18.irt;
  const g18=g18r||((usd&&oz)?oz/31.1035*0.75*usd:null);
  $('prices').innerHTML=
    card('تتر',usd,'تومان',P.usdt&&P.usdt.src)+
    (dol?card('دلار',dol,'تومان',P.dollar.src):card('دلار (تقریبی)',usd,'تومان','هم‌قیمت تتر',true))+
    card('انس جهانی طلا',oz,'دلار',P.ounce&&P.ounce.src)+
    (g18r?card('طلای ۱۸ عیار',g18,'تومان / گرم',P.g18.src):card('طلای ۱۸ عیار (تخمینی)',g18,'تومان / گرم','از انس و دلار',true))+
    card('سکه امامی',P.coin&&P.coin.irt,'تومان',P.coin?P.coin.src:'منبع افزوده نشده')+
    (ERR.length?`<div class="sub" style="grid-column:1/3;direction:ltr;text-align:left;font-size:11px">${ERR.join(' | ')}</div>`:'');
}
