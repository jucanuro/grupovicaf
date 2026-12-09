import java.util.Base64
import java.util.Properties

plugins {
    id("com.android.application")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

// Firma de publicación: android/key.properties (no se versiona). Sin él, el release
// se firma con la clave de depuración, que sirve solo para probar.
val clavesFirma = Properties().apply {
    val archivo = rootProject.file("key.properties")
    if (archivo.exists()) archivo.inputStream().use { load(it) }
}

// Los --dart-define=FCM_* también se dejan como recursos de Android: así Firebase
// arranca aunque la app esté cerrada y llegue un aviso (sin google-services.json).
val definiciones = (project.findProperty("dart-defines") as String?).orEmpty()
    .split(",").filter { it.isNotBlank() }
    .map { String(Base64.getDecoder().decode(it)).split("=", limit = 2) }
    .filter { it.size == 2 }
    .associate { it[0] to it[1] }

android {
    buildFeatures {
        resValues = true
    }

    namespace = "com.grupovicaf.app"
    compileSdk = flutter.compileSdkVersion
    ndkVersion = flutter.ndkVersion

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    defaultConfig {

        applicationId = "com.grupovicaf.app"
        // You can update the following values to match your application needs.
        // For more information, see: https://flutter.dev/to/review-gradle-config.
        minSdk = flutter.minSdkVersion
        targetSdk = flutter.targetSdkVersion
        // Uses the version code from pubspec.yaml. When using split APKs, 1000 * ABI_VERSION
        // is added automatically by Flutter. (https://developer.android.com/studio/build/configure-apk-splits#configure-APK-versions)
        // You can force using the value of versionCode by specifying the `-P force-version-code-ignoring-abi=true`
        // flag during build.
        versionCode = flutter.versionCode
        versionName = flutter.versionName
        mapOf(
            "google_api_key" to "FCM_API_KEY",
            "google_app_id" to "FCM_APP_ID",
            "gcm_defaultSenderId" to "FCM_SENDER_ID",
            "project_id" to "FCM_PROYECTO",
        ).forEach { (recurso, clave) ->
            definiciones[clave]?.takeIf { it.isNotBlank() }?.let { resValue("string", recurso, it) }
        }
    }

    signingConfigs {
        if (!clavesFirma.isEmpty) {
            create("publicacion") {
                storeFile = rootProject.file(clavesFirma.getProperty("storeFile"))
                storePassword = clavesFirma.getProperty("storePassword")
                keyAlias = clavesFirma.getProperty("keyAlias")
                keyPassword = clavesFirma.getProperty("keyPassword")
            }
        }
    }

    buildTypes {
        release {
            signingConfig = signingConfigs.findByName("publicacion") ?: signingConfigs.getByName("debug")
        }
    }
}

kotlin {
    compilerOptions {
        jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17
    }
}

flutter {
    source = "../.."
}
