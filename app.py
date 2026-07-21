import streamlit as st,pandas as pd
from pathlib import Path
R=Path(__file__).parent;df=pd.read_csv(R/"data/raw_fragmented_events.csv",parse_dates=["event_time"]);df["journey_id"]="JRN-"+df.source_ref.str.extract(r"(?:PAY-|FT0*|NSR-9000*)(\\d+)",expand=False).fillna("")
# Correlation uses origin/swift reference chains; unmatched terminal evidence is not forced.
pay=df[df.event_code=="INSTRUCTION_RECEIVED"][["source_ref","event_time","amount","currency"]].copy();pay["jid"]="JRN-CB"+pay.source_ref.str[-5:]
swiftmap=dict(zip(df[df.event_code=="SWIFT_SENT"].swift_ref,df[df.event_code=="SWIFT_SENT"].origin_ref))
out=[]
for idx,r in df.iterrows():
 candidates=[]
 for _,a in pay.iterrows():
  score=0;why=[]
  if r.origin_ref==a.source_ref:score+=65;why.append("origin_ref")
  if pd.notna(r.swift_ref) and r.swift_ref and swiftmap.get(r.swift_ref)==a.source_ref:score+=55;why.append("swift_ref")
  if r.currency==a.currency:score+=10;why.append("currency")
  if abs(r.amount-a.amount)<=.05:score+=20;why.append("amount")
  dt=(r.event_time-a.event_time).total_seconds()/3600
  if 0<=dt<=18:score+=10;why.append("time")
  if score:candidates.append((score,a.jid,"+".join(why)))
 candidates=sorted(candidates,reverse=True)
 if candidates:
  top=candidates[0];sec=candidates[1][0] if len(candidates)>1 else -1;ok=top[0]>=80 and top[0]-sec>=15
  out.append([idx,top[1],top[0],("HIGH:" if ok else "REVIEW_REQUIRED:")+top[2],ok])
 else:out.append([idx,"",0,"UNMATCHED",False])
a=pd.DataFrame(out,columns=["idx","journey_id","score","basis","accepted"]).set_index("idx");df=df.drop(columns=["journey_id"]).join(a);acc=df[df.accepted]
rules={"INSTRUCTION_RECEIVED":("VALIDATED",30),"VALIDATED":("SWIFT_SENT",60),"SWIFT_SENT":("SETTLEMENT_OBSERVED",360),"SETTLEMENT_OBSERVED":("BENEFICIARY_CONFIRMED",180),"BENEFICIARY_CONFIRMED":("TERMINAL_ACCOUNTING_CONFIRMED",180)}
S=[];L=[]
for jid,g in acc.groupby("journey_id"):
 g=g.sort_values("event_time");tr=0;direct=False;nexta=""
 for _,r in g.iterrows():
  if r.event_code in rules:
   nxt,m=rules[r.event_code];dl=r.event_time+pd.Timedelta(minutes=m);x=g[(g.event_code==nxt)&(g.event_time>=r.event_time)].event_time;obs=x.min() if len(x) else pd.NaT;sp=g[(g.event_code=="SUSPENSE_POSTED")&(g.event_time>=r.event_time)].event_time;spt=sp.min() if len(sp) else pd.NaT
   L.append([jid,r.event_time,"EXPECTATION_CREATED",nxt,dl])
   if not pd.isna(spt) and spt<dl and (pd.isna(obs) or spt<obs):direct=True;L.append([jid,spt,"DIRECT_TO_SUSPENSE",nxt,dl])
   elif pd.isna(obs):tr+=1;nexta=nxt;L.append([jid,dl,"TRIGGER_RAISED",nxt,dl])
   elif obs>dl:tr+=1;L += [[jid,dl,"TRIGGER_RAISED",nxt,dl],[jid,obs,"TRIGGER_RESOLVED",nxt,dl],[jid,obs,"MONITORING_RESUMED",nxt,dl]]
 terminal=(g.event_code=="TERMINAL_ACCOUNTING_CONFIRMED").any();closed=(g.event_code=="CLOSED").any()
 state="DIRECT_TO_SUSPENSE" if direct else ("COMPLETED_WITH_TRIGGERS" if terminal and tr else ("COMPLETION_CONFIRMED" if terminal else ("CLOSED_NOT_COMPLETION_CONFIRMED" if closed else ("TRIGGERED" if tr else "IN_FLIGHT"))))
 if terminal:nexta="NONE — COMPLETION CONFIRMED"
 elif direct:nexta="SUSPENSE INVESTIGATION / DOWNSTREAM HANDOFF"
 S.append([jid,len(g),tr,state,nexta])
summary=pd.DataFrame(S,columns=["journey_id","accepted_events","trigger_count","current_state","next_action_required"]);life=pd.DataFrame(L,columns=["journey_id","time","state","expected_action","deadline"])
truth=pd.read_csv(R/"data/validation_truth.csv");truth["journey_id"]="JRN-"+truth.truth_id;expected={"clean":"COMPLETION_CONFIRMED","multi":"COMPLETED_WITH_TRIGGERS","direct":"DIRECT_TO_SUSPENSE","closed_unconfirmed":"CLOSED_NOT_COMPLETION_CONFIRMED"};v=truth.merge(summary,on="journey_id",how="left");v["expected_state"]=v.truth_pattern.map(expected);v["correct"]=v.current_state==v.expected_state
st.set_page_config(page_title="FinIQ Product 1 Stage 5",layout="wide");st.title("FinIQ Product 1 — Integrated Proof-of-Concept & Validation");st.caption("STAGE 5 • correlation → reconstruction → next action → trigger/resolution → suspense → completion")
p=st.sidebar.radio("Navigation",["Executive Control Room","Journey Evidence","Next Action Required","Correlation Exceptions","Validation Scorecard"])
x,y,z,q=st.columns(4);x.metric("Synthetic Journeys",len(truth));y.metric("Reconstructed",len(summary));z.metric("Correlation Exceptions",(~df.accepted).sum());q.metric("State Validation",f"{v.correct.mean()*100:.1f}%")
if p=="Executive Control Room":st.dataframe(summary,use_container_width=True,hide_index=True)
elif p=="Journey Evidence":
 j=st.selectbox("Journey",summary.journey_id.tolist());st.dataframe(acc[acc.journey_id==j][["event_time","event_code","source_system","source_ref","score","basis"]],use_container_width=True,hide_index=True);st.subheader("Lifecycle");st.dataframe(life[life.journey_id==j],use_container_width=True,hide_index=True)
elif p=="Next Action Required":st.dataframe(summary[["journey_id","current_state","next_action_required","trigger_count"]],use_container_width=True,hide_index=True)
elif p=="Correlation Exceptions":st.dataframe(df[~df.accepted][["source_ref","event_time","event_code","source_system","score","basis"]],use_container_width=True,hide_index=True);st.warning("Review-required evidence cannot resolve triggers or confirm completion.")
else:st.subheader("Controlled Synthetic Truth Validation");st.metric("Journey State Accuracy",f"{v.correct.mean()*100:.1f}%");st.dataframe(v[["truth_id","truth_pattern","expected_state","current_state","correct"]],use_container_width=True,hide_index=True);st.caption("Controlled synthetic validation only — not a production performance claim.")
st.caption("Nigeria-localized synthetic/reference prototype • test assumptions require bank calibration • Product 2 out of scope")
