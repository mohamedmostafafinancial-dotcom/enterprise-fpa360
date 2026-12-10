import EmbeddedPostgres from 'embedded-postgres';
import fs from 'node:fs/promises';
const db = new EmbeddedPostgres({databaseDir:process.env.FPA_TEST_DB_DIR||'./.test-output/local-pg17',user:'postgres',password:'local-demo-owner',port:Number(process.env.FPA_DEMO_DB_PORT||55436),persistent:true});
await fs.mkdir(new URL('../.test-output',import.meta.url),{recursive:true});
const dir = process.env.FPA_TEST_DB_DIR||'./.test-output/local-pg17';
const existed=await fs.access(dir+'/PG_VERSION').then(()=>true,()=>false);
if(!existed) await db.initialise();
await db.start();
let client;
try {
 if(!existed){
   client=db.getPgClient(); await client.connect();
   await client.query("CREATE ROLE fpa_app LOGIN PASSWORD 'local-demo-app' NOSUPERUSER NOBYPASSRLS");
   for(const sql of ['001_core.sql','002_runtime_grants.sql','004_packs.sql','005_scenarios.sql','003_demo.sql']) await client.query(await fs.readFile(new URL('../db/'+sql,import.meta.url),'utf8'));
   await client.end(); client=undefined;
 }
 console.log('Local synthetic database ready on 55436');
} catch(e){if(client) await client.end(); await db.stop(); throw e;}
for(const signal of ['SIGTERM','SIGINT']) process.on(signal,async()=>{await db.stop(); process.exit(0)});
