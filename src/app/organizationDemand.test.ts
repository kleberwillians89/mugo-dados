import {describe,it,expect} from "vitest";
import {demoDemand,estimateDemand,DEMO_ORG,demandDepartments} from "./organizationDemand";
const companies=[{client_id:"demo-rede-shopping-1",name:"Shopping 1"},{client_id:"demo-rede-shopping-2",name:"Shopping 2"}];
describe("demand planning",()=>{
 it("calculates planned volumes and department-specific minutes independently",()=>{
  const design=demoDemand(DEMO_ORG,companies,"Social Media","2026-12")!;
  expect(design.map(c=>estimateDemand(c.items).quantity)).toEqual([50,45]);
  expect(estimateDemand(design.flatMap(c=>c.items)).totalMinutes).toBe(8340);
  const copy=demoDemand(DEMO_ORG,companies,"Redação","2026-12")!;
  expect(copy[0].items[0].type).toBe("Roteiro");
  expect(estimateDemand(copy.flatMap(c=>c.items)).totalMinutes).toBe(2505);
 });
 it("covers all seven departments with specific workload types and finite capacity",()=>{
  expect(demandDepartments).toEqual(["Social Media","Redação","Atendimento","Planejamento","Produção","Mídia","Relacionamento"]);
  for(const department of demandDepartments){
   const result=demoDemand(DEMO_ORG,companies,department,"2026-12")!;
   expect(result).toHaveLength(2);
   expect(result.every(c=>c.capacityMinutes>0&&estimateDemand(c.items).totalMinutes!==null)).toBe(true);
  }
  for(const [department,firstType,total] of [["Planejamento","Planejamento editorial",2370],["Produção","Captação de imagem",3990],["Mídia","Planejamento de mídia",1740],["Relacionamento","Monitoramento de comentários",1650]] as const){
   const result=demoDemand(DEMO_ORG,companies,department,"2026-12")!;
   expect(result[0].items[0].type).toBe(firstType);
   expect(estimateDemand(result.flatMap(c=>c.items)).totalMinutes).toBe(total);
  }
 });
 it("never supplies synthetic references to other organizations, mixed scopes or months",()=>{
  expect(demoDemand("real",companies,"Social Media","2026-12")).toBeNull();
  expect(demoDemand(DEMO_ORG,[companies[0],{client_id:"real",name:"Real"}],"Social Media","2026-12")).toBeNull();
  expect(demoDemand(DEMO_ORG,companies,"Social Media","2026-11")).toBeNull();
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
