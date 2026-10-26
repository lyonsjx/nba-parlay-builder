import test from 'node:test';
import assert from 'node:assert/strict';
import {researchSection} from '../web/interface-navigation.mjs';
import {stateView} from '../web/ux-states.mjs';
test('research sections keep automation and model comparisons distinct',()=>{
 for(const [heading,key] of [['Recommendation audit','overview'],['Automatic collection','overview'],['Automated Research Collection','collection'],['Exact optimizer · minutes-aware challenger','models'],['Prospective Model Comparison','models'],['Original A/B archive · combined origins','models'],['Dependency Model Coverage','coverage'],['Actual quote coverage','coverage'],['Data quality','coverage'],['Calibration','calibration'],['Recent archive receipts','archive']])assert.equal(researchSection(heading,'/shadow-validation.html')[0],key,heading);
});
test('historical validation sections retain separate uncertainty and method',()=>{
 for(const [heading,key] of [['Held-out season','results'],['Where does it help?','slices'],['Calibration · live 20-game setting','calibration'],['Uncertainty','uncertainty'],['Method & inputs','method']])assert.equal(researchSection(heading,'/backtest.html')[0],key);
});
test('saved pricing recovery is renderable while arbitrary actions remain rejected',()=>{
 const view=stateView({actions:[{action:'retry-pricing',label:'Retry saved pricing'},{action:'unknown-action',label:'Bad'}]});assert.match(view,/data-ux-action="retry-pricing"/);assert.doesNotMatch(view,/unknown-action/);
});
