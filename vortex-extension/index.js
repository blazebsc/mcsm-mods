// Vortex extension: Minecraft: Story Mode (Season 1) + TTMod mods.
//
// TTMod mods are zips with manifest.json at the archive root (the
// shape `ttmod package create` and the mcsm-mods releases produce).
// Vortex's default handling would deploy those files straight into
// the mods/ root; this extension's installer instead wraps them in a
// folder named after the mod id, which is the layout TTMod scans for.
//
// Game side mirrors the Amethyst custom-game definition shipped in
// the ttmod repo (tools/amethyst/): mods deploy to <game>/mods,
// Steam app 104754.
const Promise = require('bluebird');
const path = require('path');
const fsSync = require('fs');
const { fs, util } = require('vortex-api');

const GAME_ID = 'minecraftstorymode';
const STEAM_ID = '104754';
const EXEC = 'MinecraftStoryMode.exe';

function findGame() {
  return util.GameStoreHelper.findByAppId([STEAM_ID])
    .then((game) => game.gamePath)
    .catch(() => undefined);
}

function prepareForModding(discoveryPath) {
  // TTMod creates mods/ itself on first launch; make sure the deploy
  // target exists anyway so a first deploy never races discovery.
  return fs.ensureDirAsync(path.join(discoveryPath, 'mods'));
}

function manifestRoot(files) {
  const hit = files.find((f) => path.basename(f).toLowerCase() === 'manifest.json' &&
    (path.dirname(f) === '.' || path.dirname(f) === ''));
  if (hit) return { root: '', manifestPath: hit };
  const nested = files.find((f) => path.basename(f).toLowerCase() === 'manifest.json');
  if (nested) return { root: path.dirname(nested), manifestPath: nested };
  return null;
}

function modFolderName(manifestPath) {
  try {
    const manifest = JSON.parse(fsSync.readFileSync(manifestPath, 'utf-8'));
    if (manifest && typeof manifest.id === 'string') {
      const clean = manifest.id.replace(/[^A-Za-z0-9._-]/g, '');
      if (clean) return clean;
    }
  } catch (err) { /* fall through to the generic name */ }
  return 'ttmod-mod';
}

function testSupportedContent(files, gameId) {
  const supported = gameId === GAME_ID && manifestRoot(files) !== null;
  return Promise.resolve({ supported, requiredFiles: [] });
}

function installContent(files) {
  const found = manifestRoot(files);
  const folder = modFolderName(found.manifestPath);
  const rootPrefix = found.root ? found.root + path.sep : '';
  const instructions = files
    .filter((f) => !f.endsWith(path.sep) && (!rootPrefix || f.startsWith(rootPrefix)))
    .map((f) => ({
      type: 'copy',
      source: f,
      destination: path.join(folder, rootPrefix ? f.substr(rootPrefix.length) : f),
    }));
  return Promise.resolve({ instructions });
}

function main(context) {
  context.registerGame({
    id: GAME_ID,
    name: 'Minecraft: Story Mode',
    mergeMods: true,
    queryPath: findGame,
    queryModPath: () => 'mods',
    logo: 'gameart.png',
    executable: () => EXEC,
    requiredFiles: [EXEC],
    setup: prepareForModding,
    environment: {
      SteamAPPId: STEAM_ID,
    },
    details: {
      steamAppId: parseInt(STEAM_ID, 10),
      hashFiles: [EXEC],
    },
  });

  context.registerInstaller('ttmod-mod', 25, testSupportedContent, installContent);

  return true;
}

module.exports = {
  default: main,
};
