import {describe,it,expect} from "vitest";
import {perDelivery,requestsPer100} from "./organizationIndicators";
describe("derived executive example indicators",()=>{
 it("uses direct costs in integer cents, excluding media from the supplied numerator",()=>{
  expect(perDelivery(1000000,45)).toBe(22222);
  expect(perDelivery(2100000,70)).toBe(30000);
  expect(perDelivery(0,4)).toBe(0);
 });
 it("preserves missing data and zero denominators",()=>{
  for(const value of [null,undefined,-1,NaN,Infinity,1.5]){
   expect(perDelivery(value,4)).toBeNull();
   expect(requestsPer100(4,value)).toBeNull();
  }
  expect(perDelivery(100,0)).toBeNull();
  expect(requestsPer100(0,0)).toBeNull();
 });
 it("counts requests per hundred, not unique pieces or a capped percentage",()=>{
  expect(requestsPer100(4,45)).toBe(889);
  expect(requestsPer100(21,70)).toBe(3000);
  expect(requestsPer100(12,4)).toBe(30000);
  expect(requestsPer100(0,4)).toBe(0);
 });
});
