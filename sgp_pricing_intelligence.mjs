import fs from 'node:fs';
import {analyzePricing} from './web/sgp-pricing-intelligence.mjs';
try{process.stdout.write(JSON.stringify(analyzePricing(JSON.parse(fs.readFileSync(0,'utf8')))));}catch(e){process.stderr.write(String(e.message).slice(0,400));process.exitCode=1;}
