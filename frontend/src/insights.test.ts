import { expect,it } from 'vitest'
import { categoryRows,riskRing } from './insights'
import { categoryNames } from './reviews'

it('keeps ungraded items outside the risk ring and handles zero',()=>{
  expect(riskRing({high:0,medium:0,low:0}).fill).not.toContain('NaN')
  const ring=riskRing({high:1,medium:2,low:1})
  expect(ring.total).toBe(4)
  expect(ring.fill).toContain('25% 75%')
})

it('keeps unselected categories distinct from empty selected ones',()=>{
  const category_counts=Object.fromEntries(Object.keys(categoryNames).map(k=>[k,{
    pass:0,needs_review:0,no_evidence:0,deviation:0,incomplete:0,
  }]))
  category_counts.mandatory!.no_evidence=1
  category_counts.mandatory!.incomplete=1
  category_counts.consistency!.pass=1
  const rows=categoryRows({category_counts,categories:['mandatory','consistency','visibility']})
  expect(rows).toHaveLength(6)
  expect(rows.find(r=>r.key==='mandatory')?.total).toBe(2)
  expect(rows.find(r=>r.key==='consistency')?.widths.pass).toBe(50)
  expect(rows.find(r=>r.key==='visibility')?.state).toBe('未单列')
  expect(rows.find(r=>r.key==='top_score')?.state).toBe('未选择')
})
