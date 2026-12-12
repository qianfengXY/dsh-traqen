import path from 'node:path';
import {readOwnedJson} from './input-reference.js';
import {cleanProjectWarnings} from './project-boundaries.js';
export async function readIndexSummary({directory,cacheRoot,sourceCommit}) {
 const {value}=await readOwnedJson(path.join(directory,'index-summary.json'),cacheRoot,65536);
 if(value?.version!==1||Object.keys(value).sort().join(',')!=='analyzerVersion,edgeCount,nodeCount,projectBoundaryWarnings,sourceCommit,version'||! /^[0-9a-f]{40}$/.test(sourceCommit)||value.sourceCommit!==sourceCommit
   ||!Number.isSafeInteger(value.nodeCount)||value.nodeCount<0||!Number.isSafeInteger(value.edgeCount)||value.edgeCount<0
   ||typeof value.analyzerVersion!=='string'||value.analyzerVersion.length>256||!Array.isArray(value.projectBoundaryWarnings)||value.projectBoundaryWarnings.length>2)throw Error('Index summary rejected');
 return {...value,projectBoundaryWarnings:cleanProjectWarnings(value.projectBoundaryWarnings)};
}
