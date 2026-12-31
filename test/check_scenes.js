#!/usr/bin/env node
import fs from 'node:fs'
import vm from 'node:vm'
const source = fs.readFileSync(new URL('../web/scenes.js', import.meta.url), 'utf8')
const box = {}
vm.runInNewContext(source + '\nthis.__scenes = scenes', box)
const scenes = box.__scenes || {}
const entries = Object.entries(scenes)
const minimum = Number(process.env.MIN_SCENES || 90)
const allowUnpaired = process.env.ALLOW_UNPAIRED === '1'
const errors = []
if (entries.length < minimum) errors.push(`需要至少 ${minimum} 个场景，当前 ${entries.length} 个`)
const daytime = entries.filter(([, scene]) => scene?.when !== 'night').length
const nighttime = entries.filter(([, scene]) => scene?.when !== 'day').length
if (daytime < minimum) errors.push(`白天可用场景少于 ${minimum} 个，当前 ${daytime} 个`)
if (nighttime < minimum) errors.push(`夜间可用场景少于 ${minimum} 个，当前 ${nighttime} 个`)
const stories = new Set(), pictures = new Set(), lights = new Map(), silhouettes = new Set()
for (const [name, scene] of entries) {
  if (!scene || typeof scene !== 'object') { errors.push(`${name} 不是场景记录`); continue }
  if (!scene.light && !scene.far && !scene.shade) errors.push(`${name} 没有画面层`)
  if (!Array.isArray(scene.tale) || scene.tale.length !== 2 || scene.tale.some(line => typeof line !== 'string' || !line.trim())) {
    if (!allowUnpaired) errors.push(`${name} 必须有两行文案`)
    continue
  }
  if (!Array.isArray(scene.en) || scene.en.length !== 2 || scene.en.some(line => typeof line !== 'string' || !line.trim() || /[\u3400-\u9fff]/.test(line))) errors.push(`${name} 必须有两行英文`)
  else if (/\b(he|she|his|her|him|hers)\b/i.test(scene.en.join(' '))) errors.push(`${name} 的英文含有禁用称呼`)
  else if (stories.has(scene.en.join('\n'))) errors.push(`${name} 英文重复`)
  else stories.add(scene.en.join('\n'))
  const tale = scene.tale.join('\n')
  if (!/agent/i.test(tale) || /七号半|老分号|小括号|毛边|空指针|差一错误/.test(tale)) errors.push(`${name} 的主角只叫 Agent`)
  if (/[他她]/u.test(tale)) errors.push(`${name} 含有禁用称呼`)
  if (stories.has(tale)) errors.push(`${name} 文案重复`)
  stories.add(tale)
  const picture = [scene.light || '', scene.far || '', scene.shade || ''].join('|')
  if (pictures.has(picture)) errors.push(`${name} 画面重复`)
  pictures.add(picture)
  const silhouette = [scene.far || '', scene.shade || ''].join('|')
  if (silhouettes.has(silhouette)) errors.push(`${name} 剪影重复`)
  silhouettes.add(silhouette)
  if (scene.when && !['day', 'night'].includes(scene.when)) errors.push(`${name} 的 when 无效`)
}
if (errors.length) {
  console.error(errors.join('\n'))
  process.exit(1)
}
console.log(`scenes ${entries.length}, stories ${stories.size}, pictures ${pictures.size}, bytes ${fs.statSync(new URL('../web/scenes.js', import.meta.url)).size}`)
