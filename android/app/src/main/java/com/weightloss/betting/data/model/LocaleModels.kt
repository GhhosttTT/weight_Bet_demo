package com.weightloss.betting.data.model

data class LocaleConfig(
    val language: String,
    val source: String,
    val country: String?,
    val supported_languages: List<String> = emptyList()
)
