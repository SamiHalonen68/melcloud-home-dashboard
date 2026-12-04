package io.github.samihalonen68.lampo.data

/**
 * Contract between the phone and the watch (Wear OS Data Layer).
 * The phone publishes the session as a DataItem; the watch reads it and never asks for the password.
 * The Data Layer works only when both apps have the same applicationId and signing key.
 */
object WearContract {
    const val SESSION_PATH = "/lampo/session"
    const val KEY_URL = "url"
    const val KEY_TOKEN = "token"
    const val KEY_TS = "ts"
}
