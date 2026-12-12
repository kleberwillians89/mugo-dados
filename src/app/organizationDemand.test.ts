import {describe,it,expect} from "vitest";
import {demoDemand,estimateDemand,DEMO_ORG} from "./organizationDemand";
const companies=[{client_id:"demo-rede-shopping-1",name:"Shopping 1"},{client_id:"demo-rede-shopping-2",name:"Shopping 2"}];
describe("demand planning",()=>{
 it("calculates planned volumes and department-specific minutes independently",()=>{
  const design=demoDemand(DEMO_ORG,companies,"Criação","2026-12")!;
  expect(design.map(c=>estimateDemand(c.items).quantity)).toEqual([50,45]);
  expect(estimateDemand(design.flatMap(c=>c.items)).totalMinutes).toBe(8340);
  const copy=demoDemand(DEMO_ORG,companies,"Redação","2026-12")!;
  expect(estimateDemand(copy.flatMap(c=>c.items)).totalMinutes).toBeLessThan(8340);
 });
 it("never supplies synthetic references to other organizations, mixed scopes or months",()=>{
  expect(demoDemand("real",companies,"Criação","2026-12")).toBeNull();
  expect(demoDemand(DEMO_ORG,[companies[0],{client_id:"real",name:"Real"}],"Criação","2026-12")).toBeNull();
  expect(demoDemand(DEMO_ORG,companies,"Criação","2026-11")).toBeNull();
 });
 it("does not presume zero or extrapolate from missing or insufficient samples",()=>{
  const base={type:"Post",quantity:10,typicalMinutes:30,samples:10};
  expect(estimateDemand([base]).totalMinutes).toBe(300);
  const partial=estimateDemand([base,{...base,quantity:5,samples:9}]);
  expect(partial).toMatchObject({quantity:15,covered:10,knownMinutes:300,totalMinutes:null});
  expect(estimateDemand([{...base,typicalMinutes:null}]).totalMinutes).toBeNull();
  expect(estimateDemand([{...base,quantity:0,typicalMinutes:null}]).totalMinutes).toBe(0);
  expect(()=>estimateDemand([{...base,quantity:-1}])).toThrow();
 });
});
