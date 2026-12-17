package com.weightloss.betting.ui.checkin

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.graphics.BitmapFactory
import android.os.Bundle
import android.view.View
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import com.weightloss.betting.R
import com.weightloss.betting.ui.plan.PlanDetailActivity
import com.weightloss.betting.databinding.ActivityCheckInBinding
import com.weightloss.betting.ui.base.BaseActivity
import dagger.hilt.android.AndroidEntryPoint

@AndroidEntryPoint
class CheckInActivity : BaseActivity() {
    companion object {
        const val EXTRA_FROM_PLAN_DETAIL = "from_plan_detail"
    }

    
    private lateinit var binding: ActivityCheckInBinding
    private val viewModel: CheckInViewModel by viewModels()
    
    private var planId: String? = null
    private var selectedPhotoPath: String? = null
    private lateinit var photoUploadHelper: PhotoUploadHelper

    private val cameraLauncher = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result ->
        if (result.resultCode == Activity.RESULT_OK) {
            photoUploadHelper.handleCameraResult()
        }
    }

    private val galleryLauncher = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result ->
        if (result.resultCode == Activity.RESULT_OK) {
            photoUploadHelper.handleGalleryResult(result.data)
        }
    }

    private val cameraPermissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        if (granted) cameraLauncher.launch(photoUploadHelper.getCameraIntent())
        else Toast.makeText(this, "需要相机权限才能拍照", Toast.LENGTH_SHORT).show()
    }
        
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityCheckInBinding.inflate(layoutInflater)
        setContentView(binding.root)
            
        planId = intent.getStringExtra("PLAN_ID")

        photoUploadHelper = PhotoUploadHelper(this) { path ->
            selectedPhotoPath = path
            binding.ivPhoto.setImageBitmap(BitmapFactory.decodeFile(path))
            binding.ivPhoto.visibility = View.VISIBLE
            Toast.makeText(this, "照片已选择，提交打卡后上传", Toast.LENGTH_SHORT).show()
        }
            
        setupToolbar()
        setupObservers()
        setupListeners()
    }
    
    private fun setupToolbar() {
        setSupportActionBar(binding.toolbar)
        supportActionBar?.setDisplayHomeAsUpEnabled(true)
    }
    
    private fun setupObservers() {
        viewModel.checkInState.observe(this) { state ->
            binding.tvCheckInError.visibility = View.GONE
            binding.btnVerifyHistory.visibility = View.GONE
            binding.btnReturnPlanStatus.visibility = View.GONE
            when (state) {
                is CheckInState.Idle -> {
                    binding.progressBar.visibility = View.GONE
                    binding.btnSubmit.isEnabled = true
                }
                is CheckInState.Loading -> {
                    binding.progressBar.visibility = View.VISIBLE
                    binding.btnSubmit.isEnabled = false
                }
                is CheckInState.Success -> {
                    binding.progressBar.visibility = View.GONE
                    val queued = state.checkIn.id.startsWith("offline-")
                    val pendingReview = state.checkIn.reviewStatus.equals("pending", ignoreCase = true)
                    val message = when {
                        queued -> "打卡已存本机。联网并登录本账号后自动补传，补传后才会计入。"
                        pendingReview -> getString(R.string.check_in_saved_pending_review)
                        else -> "打卡成功"
                    }
                    Toast.makeText(
                        this,
                        message,
                        if (queued || pendingReview) Toast.LENGTH_LONG else Toast.LENGTH_SHORT
                    ).show()
                    finish()
                }
                CheckInState.PlanExpired, CheckInState.AlreadyRecorded -> {
                    val duplicate = state == CheckInState.AlreadyRecorded
                    binding.progressBar.visibility = View.GONE
                    binding.btnSubmit.isEnabled = false
                    binding.btnSubmit.visibility = View.GONE
                    binding.btnSelectPhoto.isEnabled = false
                    binding.etWeight.isEnabled = false
                    binding.etNote.isEnabled = false
                    binding.tvCheckInError.setText(
                        if (duplicate) R.string.check_in_duplicate_not_overwritten
                        else R.string.check_in_not_saved_plan_ended
                    )
                    binding.tvCheckInError.visibility = View.VISIBLE
                    if (duplicate) {
                        binding.btnVerifyHistory.visibility = View.VISIBLE
                    } else {
                        binding.btnReturnPlanStatus.visibility = View.VISIBLE
                    }
                    binding.root.post { binding.root.smoothScrollTo(0, binding.root.getChildAt(0).bottom) }
                }
                is CheckInState.Error -> {
                    binding.progressBar.visibility = View.GONE
                    binding.btnSubmit.isEnabled = true
                    binding.tvCheckInError.text = state.message
                    binding.tvCheckInError.visibility = View.VISIBLE
                    binding.btnVerifyHistory.visibility = if (state.outcomeUnknown) View.VISIBLE else View.GONE
                    binding.root.post { binding.root.smoothScrollTo(0, binding.root.getChildAt(0).bottom) }
                }
            }
        }

        viewModel.photoUploadState.observe(this) { state ->
            if (state is PhotoUploadState.Error) {
                Toast.makeText(this, state.message, Toast.LENGTH_LONG).show()
            }
        }
    }
    
    private fun setupListeners() {
        binding.btnSelectPhoto.setOnClickListener {
            showPhotoSourceDialog()
        }
        binding.btnSubmit.setOnClickListener {
            submitCheckIn()
        }
        binding.btnReturnPlanStatus.setOnClickListener {
            val id = planId ?: return@setOnClickListener
            if (!intent.getBooleanExtra(EXTRA_FROM_PLAN_DETAIL, false)) {
                startActivity(Intent(this, PlanDetailActivity::class.java).putExtra("PLAN_ID", id))
            }
            finish()
        }
        binding.btnVerifyHistory.setOnClickListener {
            planId?.let { id ->
                startActivity(Intent(this, CheckInHistoryActivity::class.java).putExtra("PLAN_ID", id))
            }
        }
    }

    private fun showPhotoSourceDialog() {
        androidx.appcompat.app.AlertDialog.Builder(this)
            .setTitle("选择照片来源")
            .setItems(arrayOf("拍照", "从相册选择")) { _, which ->
                if (which == 0) {
                    if (photoUploadHelper.hasPermissions()) {
                        cameraLauncher.launch(photoUploadHelper.getCameraIntent())
                    } else {
                        cameraPermissionLauncher.launch(Manifest.permission.CAMERA)
                    }
                } else {
                    galleryLauncher.launch(photoUploadHelper.getGalleryIntent())
                }
            }
            .setNegativeButton("取消", null)
            .show()
    }
    
    private fun submitCheckIn() {
        val weight = binding.etWeight.text.toString()
        val note = binding.etNote.text.toString().takeIf { it.isNotBlank() }
        
        if (weight.isBlank()) {
            Toast.makeText(this, "请输入体重", Toast.LENGTH_SHORT).show()
            return
        }
        
        if (planId == null) {
            Toast.makeText(this, "请先选择要打卡的计划", Toast.LENGTH_LONG).show()
            return
        }
        viewModel.createCheckIn(planId!!, weight, note, selectedPhotoPath)
    }
    
    override fun onSupportNavigateUp(): Boolean {
        finish()
        return true
    }
}
