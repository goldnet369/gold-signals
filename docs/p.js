function card(label,val,unit){return `<div class="p"><small>${label}</small><b>${val==null?'—':Math.round(val).toLocaleString('fa-IR')}</b><i>${unit}</i></div>`}
function fit(){document.querySelectorAll('#prices .p b').forEach(b=>{let s=16;b.style.fontSize=s+'px';while(b.scrollWidth>b.clientWidth&&s>8){s--;b.style.fontSize=s+'px'}})}
async function prices(){
  const $=id=>document.getElementById(id),fa=n=>Number(n).toLocaleString('fa-IR');
  let P={};
  try{const r=await fetch('prices.json?t='+Date.now(),{cache:'no-store'});if(r.ok)P=await r.json()}catch(e){}
  const T=P.tg||{};
  const usd=(P.usdt&&typeof P.usdt==='object')?P.usdt.irt:P.usdt;
  const oz=(P.ounce&&typeof P.ounce==='object')?P.ounce.usd:P.ounce;
  if(!usd&&!oz&&!T.dollar){$('prices').innerHTML='<div class="sub" style="grid-column:1/3">منتظر اولین به‌روزرسانی قیمت‌ها</div>';return}
  const ageMin=P.t?Math.round((Date.now()-Date.parse(P.t))/60000):null;
  $('upd').innerHTML=ageMin==null||isNaN(ageMin)?'':`<span class="${ageMin>90?'stale':''}">(${ageMin<1?'همین حالا':fa(ageMin)+' دقیقه پیش'})</span>`;
  const dol=T.dollar||(P.dollar&&P.dollar.irt)||null;
  const g18=T.g18||(P.g18&&P.g18.irt)||((usd&&oz)?oz/31.1035*0.75*usd:null);
  const g24=T.g24||(g18?g18/0.75:null);
  const coin=T.coin||(P.coin&&P.coin.irt)||null;
  $('prices').innerHTML=
    card('تتر',usd,'تومان')+
    card('دلار',dol,'تومان')+
    card('انس جهانی طلا',oz,'دلار')+
    card('طلای ۱۸ عیار',g18,'تومان / گرم')+
    card('طلای ۲۴ عیار',g24,'تومان / گرم')+
    card('سکه امامی',coin,'تومان')+
    card('سکه بهار آزادی',T.bahar,'تومان')+
    card('نیم سکه',T.nim,'تومان')+
    card('ربع سکه',T.rob,'تومان')+
    card('سکه یک گرمی',T.gerami,'تومان');
  fit();
}
