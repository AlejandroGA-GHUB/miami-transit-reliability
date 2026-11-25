import { checkBudget } from "./budget";
import { runMinute } from "./collect";
import { CRON_BUDGET, CRON_DISPATCH, CRON_STATIC } from "./config";
import { dispatchCompaction } from "./dispatch";
import type { Env } from "./env";
import { archiveRouteList } from "./route-list";
import { archiveStaticGtfs } from "./static-gtfs";

const fetchFn = (input: string, init?: RequestInit) => fetch(input, init);
const now = () => Date.now();

export default {
  async scheduled(controller, env) {
    switch (controller.cron) {
      case CRON_BUDGET: {
        const report = await checkBudget(env.BUCKET, env.AGENCY, now());
        const { byPrefix: _omit, ...summary } = report;
        console.log(JSON.stringify({ event: "budget", ...summary }));
        if (report.level !== "ok") console.warn(JSON.stringify({ event: "budget-alert", level: report.level }));
        break;
      }
      case CRON_STATIC: {
        console.log(JSON.stringify({ event: "static-gtfs", ...(await archiveStaticGtfs(env, fetchFn, now)) }));
        const routes = await archiveRouteList(env, fetchFn, now);
        const log = JSON.stringify({ event: "route-list", ...routes });
        if (routes.outcome === "stored") console.log(log);
        else console.warn(log);
        break;
      }
      case CRON_DISPATCH: {
        const result = await dispatchCompaction(env, fetchFn, now);
        const log = JSON.stringify({ event: "dispatch", ...result });
        if (result.outcome !== "dispatched" || result.tokenWarning) console.warn(log);
        else console.log(log);
        break;
      }
      default: {
        const result = await runMinute(env, controller.scheduledTime, fetchFn, now);
        const failed = result.feeds.filter((f) => !f.ok);
        const log = JSON.stringify({ event: "collect", ...result });
        if (failed.length > 0 || result.paused.length > 0) console.warn(log);
        else console.log(log);
      }
    }
  },
} satisfies ExportedHandler<Env>;
