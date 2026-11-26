import * as SQLite from 'expo-sqlite';
import type {AuctionBidInput} from '@nexahoreca/api-client';
let database:Promise<SQLite.SQLiteDatabase>|null=null;
async function open(){database??=(async()=>{const db=await SQLite.openDatabaseAsync('nexahoreca-auctions.db');await db.execAsync('CREATE TABLE IF NOT EXISTS uncertain_bids (scope TEXT PRIMARY KEY NOT NULL, body TEXT NOT NULL)');return db;})();return database;}
/** Uncertain online submissions only. This store is never consumed by offline sync. */
export const auctionPending={
 async get(scope:string){const row=await(await open()).getFirstAsync<{body:string}>('SELECT body FROM uncertain_bids WHERE scope=?',scope);return row?JSON.parse(row.body) as AuctionBidInput:null;},
 async save(scope:string,body:AuctionBidInput){const db=await open();await db.runAsync('INSERT INTO uncertain_bids(scope,body) VALUES(?,?) ON CONFLICT(scope) DO NOTHING',scope,JSON.stringify(body));const existing=await db.getFirstAsync<{body:string}>('SELECT body FROM uncertain_bids WHERE scope=?',scope);if(existing?.body!==JSON.stringify(body))throw new Error('Another uncertain submission already exists. Recover it before bidding again.');},
 async remove(scope:string){await(await open()).runAsync('DELETE FROM uncertain_bids WHERE scope=?',scope);},
};
