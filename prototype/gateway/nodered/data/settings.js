/**
 * Smart Parking ISGA - configuration Node-RED de la passerelle edge.
 *
 * - HTTPS obligatoire (certificat de la PKI du laboratoire) ;
 * - editeur reserve a l'administrateur (/editor), API et page d'administration
 *   protegees par le compte du gestionnaire, page publique sans donnee personnelle ;
 * - secrets lus dans l'environnement (fichier .env), jamais dans flows.json ;
 * - installation de modules depuis l'editeur desactivee (durcissement, BNF-10).
 */
const fs = require('fs');
const bcrypt = require('bcryptjs');

function requis(nom) {
    const valeur = process.env[nom];
    if (!valeur) {
        throw new Error('Variable d\'environnement manquante : ' + nom);
    }
    return valeur;
}

function hache(motDePasse) {
    return bcrypt.hashSync(motDePasse, 8);
}

// Compte du gestionnaire : protege toutes les routes des noeuds "http in" (API, page /admin).
// La page publique (/public/) et le WebSocket public restent accessibles sans compte.
const GESTIONNAIRE = requis('GESTIONNAIRE_USER');
const GESTIONNAIRE_HASH = hache(requis('GESTIONNAIRE_PASSWORD'));

function authentifierGestionnaire(req, res, next) {
    const entete = req.headers.authorization || '';
    if (entete.startsWith('Basic ')) {
        const decode = Buffer.from(entete.slice(6), 'base64').toString('utf8');
        const separateur = decode.indexOf(':');
        const utilisateur = decode.slice(0, separateur);
        const motDePasse = decode.slice(separateur + 1);
        if (separateur > 0 && utilisateur === GESTIONNAIRE && bcrypt.compareSync(motDePasse, GESTIONNAIRE_HASH)) {
            return next();
        }
    }
    res.set('WWW-Authenticate', 'Basic realm="Smart Parking - administration", charset="UTF-8"');
    res.status(401).json({ ok: false, erreur: 'authentification requise' });
}

module.exports = {
    uiPort: 1880,
    flowFile: 'flows.json',
    flowFilePretty: true,
    // flows_cred.json est regenere a chaque demarrage depuis l'environnement
    credentialSecret: false,

    https: {
        key: fs.readFileSync('/certs/server.key'),
        cert: fs.readFileSync('/certs/server.crt')
    },
    requireHttps: true,

    httpAdminRoot: '/editor',
    httpNodeRoot: '/',
    httpStatic: [{ path: '/data/public', root: '/public/' }],

    adminAuth: {
        type: 'credentials',
        users: [{
            username: requis('NODERED_ADMIN_USER'),
            password: hache(requis('NODERED_ADMIN_PASSWORD')),
            permissions: '*'
        }]
    },
    httpNodeMiddleware: authentifierGestionnaire,

    functionExternalModules: false,
    functionTimeout: 5,
    exportGlobalContextKeys: false,
    externalModules: {
        autoInstall: false,
        palette: { allowInstall: false },
        modules: { allowInstall: false }
    },
    diagnostics: { enabled: false, ui: false },
    telemetry: { enabled: false },
    apiMaxLength: '100kb',

    logging: {
        console: { level: 'info', metrics: false, audit: false }
    },
    editorTheme: {
        page: { title: 'Smart Parking ISGA - Node-RED' },
        header: { title: 'Smart Parking ISGA - passerelle edge' },
        projects: { enabled: false },
        tours: false
    }
};
