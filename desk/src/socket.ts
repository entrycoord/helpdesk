import { io } from "socket.io-client";
import { socketUrl } from "./socketUrl";

// extend window object
declare global {
  interface Window {
    site_name: string;
    socketio_port?: number | string | null;
  }
}

export function initSocket() {
  const url = socketUrl(
    window.location,
    window.site_name,
    window.socketio_port
  );

  const socket = io(url, {
    withCredentials: true,
    reconnectionAttempts: 5,
  });

  return socket;
}

export const socket = initSocket();
