// Lamplit for Android: the sections of the home server (Movies, Music, Books, Tube) in WebView tabs, for Android TV /
// Google TV (remote control) and phones. Built on GitHub Actions (.github/workflows/android.yml). Release signing comes from environment variables
// (KEYSTORE_FILE, KEYSTORE_PASSWORD, KEY_ALIAS, KEY_PASSWORD); without them the debug key is used, with a warning,
// except when REQUIRE_RELEASE_SIGNING=true (CI push builds): then the release build fails.
plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

val releaseKeystore: String? = System.getenv("KEYSTORE_FILE")?.takeIf { it.isNotBlank() }
val requireReleaseSigning = System.getenv("REQUIRE_RELEASE_SIGNING") == "true"

android {
    namespace = "io.github.setst.movies"
    compileSdk = 35

    defaultConfig {
        applicationId = "io.github.setst.movies"
        minSdk = 21
        targetSdk = 35
        versionCode = (System.getenv("VERSION_CODE") ?: "1").toInt()
        versionName = System.getenv("VERSION_NAME") ?: "1.0"
    }

    signingConfigs {
        create("release") {
            releaseKeystore?.let { ks ->
                storeFile = file(ks)
                storePassword = System.getenv("KEYSTORE_PASSWORD")
                keyAlias = System.getenv("KEY_ALIAS")
                keyPassword = System.getenv("KEY_PASSWORD")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName(if (releaseKeystore != null) "release" else "debug")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

// A release APK signed with the debug key installs, but it cannot update an app signed with the release key (and the
// release key's app cannot update it): say so loudly, and refuse where a release key is required.
tasks.matching { it.name == "packageRelease" }.configureEach {
    doFirst {
        val ks = releaseKeystore
        val problem = when {
            ks == null -> "KEYSTORE_FILE is not set: the release APK would be signed with the DEBUG key"
            !project.file(ks).isFile -> "KEYSTORE_FILE=$ks is not a file"
            System.getenv("KEYSTORE_PASSWORD").isNullOrEmpty() || System.getenv("KEY_ALIAS").isNullOrEmpty() ||
                System.getenv("KEY_PASSWORD").isNullOrEmpty() -> "KEYSTORE_PASSWORD, KEY_ALIAS or KEY_PASSWORD is not set"
            else -> null
        }
        if (problem != null) {
            if (requireReleaseSigning || ks != null) throw GradleException("Release signing: $problem")
            logger.warn("WARNING: release signing: $problem (set KEYSTORE_FILE, KEYSTORE_PASSWORD, KEY_ALIAS, KEY_PASSWORD)")
        }
    }
}

dependencies {
    // Material 3: the theme, the bottom navigation bar, switches and fields of the settings screen
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("com.google.android.material:material:1.12.0")
}
