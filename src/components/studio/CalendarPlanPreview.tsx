import {useState} from "react";
import {addDays,fromKey,mondayOf} from "../../app/studioCalendar";
import {type CalendarPlanReview} from "../../app/calendarPlan";
import {STUDIO_FORMATS,type StudioFormat} from "../../app/studio";

export default function CalendarPlanPreview({review}:{review:CalendarPlanReview}){
  const weekly=review.period_end===addDays(review.period_start,7);
  const [week,setWeek]=useState(weekly);
  const [cursor,setCursor]=useState(mondayOf(review.period_start));
  const start=week?cursor:mondayOf(review.period_start);
  const end=week?addDays(cursor,7):addDays(mondayOf(addDays(review.period_end,-1)),7);
  const days:string[]=[];
  for(let day=start;day<end;day=addDays(day,1))days.push(day);
  return <section className="calendarPlanPreview">
    <h3>Calendário de Postagens · v{review.version}</h3>
    <p>{fromKey(review.period_start).toLocaleDateString("pt-BR")} a {fromKey(addDays(review.period_end,-1)).toLocaleDateString("pt-BR")} · {review.snapshot.length} pautas</p>
    <p>Aprovação do planejamento de datas, não das peças individuais.</p>
    {!weekly?<div className="studioTabs">
      <button type="button" className={!week?"is-active":""} onClick={()=>setWeek(false)}>Mês</button>
      <button type="button" className={week?"is-active":""} onClick={()=>setWeek(true)}>Semana</button>
      {week?<><button type="button" disabled={cursor<=mondayOf(review.period_start)} onClick={()=>setCursor(addDays(cursor,-7))}>‹</button><button type="button" disabled={addDays(cursor,7)>=review.period_end} onClick={()=>setCursor(addDays(cursor,7))}>›</button></>:null}
    </div>:null}
    <div className="calendarPlanScroll"><div className="calendarPlanGrid">
      {["Seg","Ter","Qua","Qui","Sex","Sáb","Dom"].map(d=><b key={d}>{d}</b>)}
      {days.map(day=><div key={day} className={day<review.period_start||day>=review.period_end?"is-outside":""}>
        <small>{fromKey(day).toLocaleDateString("pt-BR",{day:"2-digit",month:"2-digit"})}</small>
        {review.snapshot.filter(p=>p.day===day).map(p=><article key={p.id}><small>{p.time} · {p.channel} · {STUDIO_FORMATS[p.format as StudioFormat]||p.format}</small><strong>{p.title}</strong>{p.pillar?<small>{p.pillar}</small>:null}</article>)}
      </div>)}
    </div></div>
  </section>;
}
