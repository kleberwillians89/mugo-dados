import {describe,it,expect} from "vitest";
import {project,validPremise,type Reference,type Premise,type Action} from "./privateScenario";
const reference:Reference={fictional:false,reviewed:true,companies:[{id:"x",name:"X",deliveries:10,requests:2},{id:"y",name:"Y",deliveries:5,requests:1}],workers:[{id:"a",name:"A",department:"Social Media",minutes:9600,allocations:[{client_id:"x",basis_points:10000}]},{id:"b",name:"B",department:"Social Media",minutes:9600,allocations:[{client_id:"y",basis_points:10000}]}],demands:[{client_id:"x",department:"Social Media",minutes:12000},{client_id:"y",department:"Social Media",minutes:7200}]};
const p=(kind:Premise["kind"],subject_id:string,value:number):Premise=>({kind,subject_id,department:null,value});
const premises=[p("fee","x",1000000),p("fee","y",800000),p("other","x",100000),p("other","y",100000),p("worker_cost","a",500001),p("worker_cost","b",400001)];
const a=(kind:Action["kind"],patch:Partial<Action>):Action=>({kind,client_id:null,target_id:null,worker_id:null,department:null,bps:null,minutes:null,cents:null,one_time_cents:null,label:"",...patch});
describe("private simulation",()=>{
 it("conserves cost and checks both ends of a transfer",()=>{
  const base=project(reference,premises,[]),result=project(reference,premises,[a("move",{worker_id:"b",client_id:"y",target_id:"x",bps:2500})]);
  expect(result.team).toBe(base.team);
  expect(result.total).toBe(base.total);
  expect(result.rows[0].departments[0]).toMatchObject({capacity:12000,demand:12000,delta:0});
  expect(result.rows[1].departments[0]).toMatchObject({capacity:7200,demand:7200,delta:0});
  expect(result.rows.reduce((s,c)=>s+c.team!,0)+result.unallocated!).toBe(result.team);
  expect(reference.workers[1].allocations).toEqual([{client_id:"y",basis_points:10000}]);
 });
 it("never removes a worker cost when a client is lost",()=>{
  const result=project(reference,premises,[a("lose_client",{client_id:"y"})]);
  expect(result.team).toBe(900002);expect(result.unallocated).toBe(400001);expect(result.rows[1].fee).toBe(0);
 });
 it("accounts for hire, dismissal and replacement, with unknown costs kept unknown",()=>{
  const hired=project(reference,premises,[a("hire",{client_id:"x",department:"Social Media",minutes:2400,cents:100000,one_time_cents:0})]);
  expect(hired.total).toBe(1200002);expect(hired.rows[0].departments[0].capacity).toBe(12000);
  const dismissed=project(reference,premises,[a("dismiss",{worker_id:"a",one_time_cents:800000})]);
  expect(dismissed.team).toBe(400001);expect(dismissed.once).toBe(800000);expect(dismissed.rows[0].departments[0].capacity).toBe(0);
  const replaced=project(reference,premises,[a("replace",{worker_id:"a",minutes:null,cents:300000})]);
  expect(replaced.team).toBe(700001);expect(replaced.rows[0].departments[0].capacity).toBeNull();expect(replaced.once).toBeNull();
 });
 it("fails closed for foreign clients and impossible dedication; missing data is not zero",()=>{
  expect(()=>project(reference,premises,[a("move",{worker_id:"b",client_id:"y",target_id:"foreign",bps:5000})])).toThrow();
  expect(()=>project(reference,premises,[a("move",{worker_id:"b",client_id:"x",target_id:"y",bps:5000})])).toThrow();
  expect(project(reference,[],[]).total).toBeNull();
  expect(project({...reference,reviewed:false},premises,[]).rows[0].departments[0].capacity).toBeNull();
  expect(validPremise(p("fee","foreign",100),reference)).toBe(false);
 });
});
