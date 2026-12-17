package com.weightloss.betting.data.model

import com.google.gson.JsonDeserializationContext
import com.google.gson.JsonDeserializer
import com.google.gson.JsonElement
import com.google.gson.JsonParseException
import java.lang.reflect.Type
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

/** Plan deadlines use ISO offsets. Datetimes without an offset from the API are UTC. */
class PlanDeadlineDeserializer : JsonDeserializer<Date> {
    private val deadline = Regex("""^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d+))?(Z|[+-]\d{2}:\d{2})?$""")

    override fun deserialize(json: JsonElement, type: Type, context: JsonDeserializationContext): Date {
        val match = deadline.matchEntire(json.asString)
            ?: throw JsonParseException("Invalid plan deadline")
        val (seconds, fraction, offset) = match.destructured
        val normalized = "$seconds.${fraction.padEnd(3, '0').take(3)}${offset.ifEmpty { "Z" }}"
        val parser = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss.SSSXXX", Locale.US).apply {
            timeZone = TimeZone.getTimeZone("UTC")
            isLenient = false
        }
        return try {
            parser.parse(normalized) ?: throw JsonParseException("Invalid plan deadline")
        } catch (error: java.text.ParseException) {
            throw JsonParseException("Invalid plan deadline", error)
        }
    }
}
