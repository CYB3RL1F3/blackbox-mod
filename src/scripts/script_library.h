/*
 * The built-in functions of level 2 that call the script's own functions, written as script (2.13, script_reader.h).
 * They are read with a script that names them. `this` is the list, the text or the promise. One that needs another
 * comes before it.
 */
#ifndef SCRIPT_LIBRARY_H
#define SCRIPT_LIBRARY_H
#define SC_LIBRARY(X) \
    X(ALLSETTLED, \
        "allSettled(l){return new Promise(y=>{const r=[];let c=1,i=0;const e=()=>{if(!--c)y(r)};for(const p of l){" \
        "const k=i++;c++;Promise.resolve(p).then(value=>{r[k]={status:'fulfilled',value};e()}," \
        "reason=>{r[k]={status:'rejected',reason};e()})}e()})}") \
    X(TOSORTED, "toSorted(f){return this.slice().sort(f)}") \
    X(ALL, \
        "all(l){return new Promise((y,n)=>{const r=[];let c=0,i=0;for(const p of l){const k=i++;c++;" \
        "Promise.resolve(p).then(v=>{r[k]=v;if(!--c)y(r)},n)}if(!c)y(r)})}") \
    X(RACE, "race(l){return new Promise((y,n)=>{for(const p of l)Promise.resolve(p).then(y,n)})}") \
    X(ANY, \
        "any(l){return new Promise((y,n)=>{let c=0;const e=()=>{if(!--c)n(new Error('All promises were rejected'))};" \
        "c++;for(const p of l){c++;Promise.resolve(p).then(y,e)}e()})}") \
    X(FINALLY_, \
        "finally_(f){return this.then(v=>Promise.resolve(f()).then(()=>v)," \
        "e=>Promise.resolve(f()).then(()=>{throw e}))}") \
    X(FROM_, \
        "from_(l,f){let r=[];if(l.length>=0&&typeof l==='object'&&!Array.isArray(l))" \
        "for(let i=0;i<l.length;i++)r.push(l[i]);else r=[...l];return f?r.map((x,i)=>f(x,i)):r}") \
    X(MAP_, \
        "map(f){const n=this.length,r=Array(n);for(let i=0;i<n&&i<this.length;i++)r[i]=f(this[i],i,this);return r}") \
    X(FILTER, \
        "filter(f){const r=[],n=this.length;for(let i=0;i<n&&i<this.length;i++){const x=this[i];" \
        "if(f(x,i,this))r[r.length]=x}return r}") \
    X(REDUCE, \
        "reduce(f,...s){const n=this.length;let i=0,r=s[0];if(!s.length){if(!n)throw new TypeError(" \
        "'Reduce of empty array with no initial value');r=this[i++]}" \
        "for(;i<n&&i<this.length;i++)r=f(r,this[i],i,this);return r}") \
    X(REDUCERIGHT, \
        "reduceRight(f,...s){let i=this.length,r=s[0];if(!s.length){if(!i)throw new TypeError(" \
        "'Reduce of empty array with no initial value');r=this[--i]}" \
        "while(i-->0)r=f(r,this[i],i,this);return r}") \
    X(FOREACH, \
        "forEach(f){if(Array.isArray(this))for(let i=0,n=this.length;i<n&&i<this.length;i++)f(this[i],i,this);" \
        "else for(const[k,v]of this.entries())f(v,k,this)}") \
    X(SOME, \
        "some(f){for(let i=0,n=this.length;i<n&&i<this.length;i++)if(f(this[i],i,this))return true;return false}") \
    X(EVERY, \
        "every(f){for(let i=0,n=this.length;i<n&&i<this.length;i++)if(!f(this[i],i,this))return false;return true}") \
    X(FIND, "find(f){for(let i=0,n=this.length;i<n;i++){const x=this[i];if(f(x,i,this))return x}}") \
    X(FINDINDEX, "findIndex(f){for(let i=0,n=this.length;i<n;i++)if(f(this[i],i,this))return i;return -1}") \
    X(FINDLAST, "findLast(f){for(let i=this.length;i-->0;){const x=this[i];if(f(x,i,this))return x}}") \
    X(FINDLASTINDEX, "findLastIndex(f){for(let i=this.length;i-->0;)if(f(this[i],i,this))return i;return -1}") \
    X(FLATMAP, \
        "flatMap(f){const r=[],n=this.length;for(let i=0;i<n&&i<this.length;i++){const x=f(this[i],i,this);" \
        "if(Array.isArray(x))r.push(...x);else r.push(x)}return r}") \
    X(FLAT, \
        "flat(d=1){const r=[];for(let i=0;i<this.length;i++){const x=this[i];" \
        "if(d>0&&Array.isArray(x))r.push(...x.flat(d-1));else r.push(x)}return r}") \
    X(SORT, \
        "sort(f){if(this.sort_(f))return this;" \
        "const c=f?\?((x,y)=>{const a=String(x),b=String(y);return a<b?-1:a>b?1:0});" \
        "let a=[];for(const x of this)if(x!==undefined)a.push(x);" \
        "let b=a.slice();const n=a.length;for(let w=1;w<n;w*=2){for(let i=0;i<n;i+=2*w){" \
        "const m=Math.min(i+w,n),e=Math.min(m+w,n);let p=i,q=m;" \
        "for(let k=i;k<e;k++)b[k]=p<m&&(q>=e||!(c(a[p],a[q])>0))?a[p++]:a[q++]}const t=a;a=b;b=t}" \
        "for(let i=0;i<this.length;i++)this[i]=a[i];return this}") \
    X(JOIN_, \
        "join_(s=','){let r='';for(let i=0;i<this.length;i++){const x=this[i];if(i)r+=s;" \
        "if(x!==undefined&&x!==null)r+=`${x}`}return r}") \
    X(PADSTART, \
        "padStart(n,s=' '){const t=String(this);let p='';if(s==='')return t;while(p.length+t.length<n)p+=s;" \
        "return p.slice(0,Math.max(0,n-t.length))+t}") \
    X(PADEND, \
        "padEnd(n,s=' '){const t=String(this);let p='';if(s==='')return t;while(p.length+t.length<n)p+=s;" \
        "return t+p.slice(0,Math.max(0,n-t.length))}") \
    X(REPLACE, \
        "replace(a,b){const i=this.indexOf(a);return i<0?this:" \
        "this.slice(0,i)+(typeof b==='function'?b(a,i,this):b)+this.slice(i+a.length)}") \
    X(REPLACEALL, \
        "replaceAll(a,b){let r='',s=0;for(;;){const i=this.indexOf(a,s);if(i<0||s>this.length)return r+this.slice(s);" \
        "r+=this.slice(s,i)+(typeof b==='function'?b(a,i,this):b)+(a?'':this.charAt(i));s=i+(a.length||1)}}") \
    X(FROMENTRIES, "fromEntries(l){const o={};for(const[k,v]of l)o[k]=v;return o}")
#endif
