import {describe,it,expect} from "vitest";
import {simulateScenario,compareScenarios,type ScenarioBase,type ScenarioAction} from "./organizationScenario";
const base:ScenarioBase[]=[{id:"a",team:100000,other:20000,media:50000},{id:"b",team:200000,other:10000,media:60000}];
describe("monthly scenario",()=>{
 it("combines recurring decisions and a single extraordinary cost without mutating the baseline",()=>{
   const copy=structuredClone(base);
   const r=simulateScenario(base,[{kind:"hire",company:"a",amount:40000},{kind:"dismiss",company:"b",amount:20000},{kind:"extra",company:"b",amount:10000},{kind:"mediaIncrease",company:"a",amount:15000}],3);
   expect(r.base.direct).toBe(330000);expect(r.projected.direct).toBe(350000);
   expect(r.projected.periodDirect).toBe(1060000);expect(r.projected.periodMedia).toBe(375000);expect(base).toEqual(copy);
 });
 it("redistributes without increasing the portfolio total",()=>{
   const r=simulateScenario(base,[{kind:"transfer",company:"b",target:"a",amount:50000}],1);
   expect(r.projected.direct).toBe(r.base.direct);expect(r.units[0].projected.team).toBe(150000);expect(r.units[1].projected.team).toBe(150000);
 });
 it("preserves missing values and rejects adjusting an unknown balance",()=>{
   const incomplete=[{...base[0],team:null},base[1]];
   expect(simulateScenario(incomplete,[],1).projected.direct).toBeNull();
   expect(()=>simulateScenario(incomplete,[{kind:"hire",company:"a",amount:100}],1)).toThrow(/indisponível/);
 });
 it("rejects negative balances, unknown units, same unit transfers and fractional cents",()=>{
   expect(()=>simulateScenario(base,[{kind:"dismiss",company:"a",amount:100001}],1)).toThrow();
   expect(()=>simulateScenario(base,[{kind:"hire",company:"c",amount:100}],1)).toThrow();
   expect(()=>simulateScenario(base,[{kind:"transfer",company:"a",target:"a",amount:100}],1)).toThrow();
   expect(()=>simulateScenario(base,[{kind:"hire",company:"a",amount:1.5}],1)).toThrow();
   expect(()=>simulateScenario(base,[],13)).toThrow();
 });
 it("handles explicit zero and exact cents",()=>{
   const r=simulateScenario([{id:"a",team:0,other:0,media:0}],[{kind:"expenseIncrease",company:"a",amount:1}],12);
   expect(r.projected.periodDirect).toBe(12);expect(r.projected.periodMedia).toBe(0);
 });
});

describe("independent alternatives",()=>{
 it("compares A and B on the same original baseline, with independent monthly and one-off changes",()=>{
   const a:ScenarioAction[]=[{kind:"hire",company:"a",amount:50000},{kind:"extra",company:"a",amount:9000}];
   const b:ScenarioAction[]=[{kind:"transfer",company:"b",target:"a",amount:40000},{kind:"expenseDecrease",company:"a",amount:10000},{kind:"mediaIncrease",company:"b",amount:2000}];
   const original=structuredClone({base,a,b});
   const r=compareScenarios(base,a,b,3);
   expect(r.reference.periodDirect).toBe(990000);
   expect(r.a.periodDirect).toBe(1149000);
   expect(r.b.periodDirect).toBe(960000);
   expect(r.deltaA.periodDirect).toBe(159000);
   expect(r.deltaB.periodDirect).toBe(-30000);
   expect(r.deltaBA.periodDirect).toBe(-189000);
   expect(r.deltaBA.periodMedia).toBe(6000);
   expect(r.units[0].a.team).toBe(150000);
   expect(r.units[0].b.team).toBe(140000);
   expect(r.units[1].b.team).toBe(160000);
   expect(r.units.reduce((n,u)=>n+u.deltaBA.periodDirect!,0)).toBe(r.deltaBA.periodDirect);
   expect({base,a,b}).toEqual(original);
 });
 it("changes both horizons together; never multiplies a one-off charge",()=>{
   const a:ScenarioAction[]=[{kind:"extra",company:"a",amount:10000}];
   expect(compareScenarios(base,a,[],1).deltaBA.periodDirect).toBe(-10000);
   expect(compareScenarios(base,a,[],12).deltaBA.periodDirect).toBe(-10000);
   expect(compareScenarios(base,[],[],12).deltaBA.periodDirect).toBe(0);
 });
 it("retains unknowns and never uses A's increase to fund B's decrease",()=>{
   const incomplete=[{...base[0],media:null},base[1]];
   const r=compareScenarios(incomplete,[],[{kind:"hire",company:"a",amount:100}],1);
   expect(r.deltaBA.periodMedia).toBeNull();
   expect(r.deltaBA.periodDirect).toBe(100);
   expect(()=>compareScenarios(base,[{kind:"hire",company:"a",amount:200000}],[{kind:"dismiss",company:"a",amount:200000}],1)).toThrow();
 });
});
