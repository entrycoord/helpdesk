// The realtime endpoint of the current site.
//
// Behind a proxy or in production the page has no port (or a proxy port) and the websocket service is
// reached on the page origin ("/socket.io"). A page with a port is a bench dev server: the websocket
// service listens on the site's socketio_port next to it. The port comes from the page boot (site
// config), never from the build, so one build works for every site and proxy layout.

export type SocketPageLocation = {
  protocol: string;
  hostname: string;
  port: string;
};

export function socketUrl(
  location: SocketPageLocation,
  siteName: string,
  socketioPort?: number | string | null
): string {
  const port = location.port && socketioPort ? `:${socketioPort}` : "";
  const protocol = location.protocol === "http:" ? "http" : "https";
  const sitePath = `/${siteName || location.hostname}`;
  if (location.port && !port) {
    // a port but no configured socketio port: same origin, the proxy serves /socket.io
    return `${protocol}://${location.hostname}:${location.port}${sitePath}`;
  }
  return `${protocol}://${location.hostname}${port}${sitePath}`;
}
