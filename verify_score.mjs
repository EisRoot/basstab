import {readFileSync,readdirSync} from 'node:fs';
import {createRequire} from 'node:module';
const require=createRequire(new URL('./work/score2/validation/package.json',import.meta.url));
const {importer}=require('@coderline/alphatab');
import {strict as assert} from 'node:assert';
const formats=process.argv.slice(2);
for (let format of formats.length ? formats : ['gp5','musicxml']){
 const paths=readdirSync('output/'+format).filter(x=>x.endsWith('.'+format)).sort();
 assert.equal(paths.length,7);
 for(let [ix,p] of paths.entries()){
   let hits=JSON.parse(readFileSync('work/score2/results/'+p.slice(0,2)+'/events.json','utf8'));
   let sc=importer.ScoreLoader.loadScoreFromBytes(new Uint8Array(readFileSync('output/'+format+'/'+p)));
   let st=sc.tracks[0].staves[0]; let attacks=[];let techs=0;
   console.log(p,st.tuning,sc.masterBars.length,'bars',sc.tempo,'bpm');
   assert.deepEqual(st.tuning,[43,38,33,28]);
   assert.equal(sc.masterBars.length,[178,179,121,96,86,143,190][ix]);
   for(let b of st.bars){
    for(let bt of b.voices[0].beats){
     for(let n of bt.notes){
        let start=bt.absolutePlaybackStart/40,end=start+bt.playbackDuration/40;
        let pitch=n.realValue,str=5-n.string,fr=n.fret;
        if(n.isTieDestination){
           assert.equal(attacks.at(-1)[1],start);
           assert.equal(attacks.at(-1)[2],pitch);
           attacks.at(-1)[1]=end;
        }else{attacks.push([start,end,pitch,str,fr])}
        if(n.slideOutType||n.slideInType||n.isHammerPullOrigin)techs++;
     }
    }
   }
   console.log('  ',attacks.length,'attacks',techs,'techniques');
   for(let j=0;j<hits.length;j++){
     let h=hits[j];
     assert.deepEqual(attacks[j],[h.tick,h.off,h.midi,h.string,h.fret],p+' note '+j);
   }
   assert.equal(attacks.length,hits.length);
   if(ix===2){
    for(let [j,val] of [[68,130],[100,65]])assert.equal(sc.masterBars[j].tempoAutomations.at(-1).value,val);
    assert.equal(sc.masterBars[116].timeSignatureNumerator,6);
   }
   if(ix===1)assert.equal(sc.masterBars[44].timeSignatureDenominator,8);
 }
}
