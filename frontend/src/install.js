// Capture the one-shot event before the lazy dashboard loads.
let promptEvent;
let installed = false;
const changed = () => window.dispatchEvent(new Event('spendsmart:install'));
window.addEventListener('beforeinstallprompt', event => {
  event.preventDefault();
  promptEvent = event;
  changed();
});
window.addEventListener('appinstalled', () => {
  installed = true;
  promptEvent = null;
  changed();
});

export const standalone = () => installed || window.matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
export const canInstall = () => Boolean(promptEvent);
export async function install() {
  const event = promptEvent;
  if (!event) return false;
  promptEvent = null;
  changed();
  await event.prompt();
  return (await event.userChoice).outcome === 'accepted';
}
